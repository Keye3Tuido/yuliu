package io.yuliu.mobile;

import android.Manifest;
import android.app.*;
import android.content.*;
import android.content.pm.*;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.Toast;
import java.io.File;
import java.util.concurrent.*;

public final class DictationService extends Service {
    static final String STOP = "stop", CANCEL = "cancel";
    static final String IDLE = "未开启";
    static final long MAX_MS = 120000;
    private static final int ID = 41;
    private static final String CHANNEL = "dictation";
    // Application and service share a process. Read and notify only on the main thread.
    static DictationService active;
    static String last = "", status = IDLE, preview = "";
    static Runnable refresh;
    private final Handler main = new Handler(Looper.getMainLooper());
    private static final ExecutorService engineThread = Executors.newSingleThreadExecutor();
    private final ExecutorService mic = Executors.newSingleThreadExecutor();
    private final Press press = new Press();
    private final Runnable limit = () -> act(press.end(false));
    private FloatingPad pad;
    private Recognizer model;
    private Utterance current;
    private boolean closing, loaded, registered;
    private final BroadcastReceiver screen = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) { shutdown("锁屏已停止，请重新开启"); }
    };

    static void update() { if (refresh != null) refresh.run(); }
    static void forget() { last = ""; update(); if (active != null) active.render(false); }
    static boolean canRecord(Context c) {
        return c.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                && Settings.canDrawOverlays(c);
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        String action = intent == null ? STOP : intent.getAction();
        if (STOP.equals(action)) shutdown(IDLE);
        else if (CANCEL.equals(action)) cancel();
        else if (pad == null && !closing) prepare();
        return START_NOT_STICKY;
    }

    private void prepare() {
        try {
            if (!canRecord(this) || getSystemService(KeyguardManager.class).isKeyguardLocked()) {
                shutdown("请先解锁并允许麦克风和悬浮窗"); return;
            }
            NotificationManager nm = getSystemService(NotificationManager.class);
            nm.createNotificationChannel(new NotificationChannel(CHANNEL,"离线听写",NotificationManager.IMPORTANCE_LOW));
            // Android 14 checks while-in-use permission at creation. Start from visible UI.
            startForeground(ID, notice("准备离线模型"), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            active = this; status = "准备离线模型…";
            registerReceiver(screen, new IntentFilter(Intent.ACTION_SCREEN_OFF)); registered = true;
            pad = new FloatingPad(this); render(false);
            engineThread.execute(() -> {
                try {
                    model = new Recognizer(getAssets(), new File(getNoBackupFilesDir(), "asr"));
                    main.post(() -> {
                        if (closing) return;
                        loaded = true; status = "已待命 · 麦克风关闭"; render(false);
                    });
                } catch (Exception | LinkageError e) {
                    main.post(() -> shutdown("模型启动失败，请留出 400 MB 空间并重新开启"));
                }
            });
        } catch (RuntimeException e) { shutdown("无法开启待命，请从应用前台检查授权后重试"); }
    }

    private PendingIntent command(String verb, int code) {
        return PendingIntent.getService(this,code,new Intent(this,getClass()).setAction(verb),
                PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
    }

    private Notification notice(String text) {
        PendingIntent home = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder n = new Notification.Builder(this,CHANNEL)
                .setSmallIcon(getApplicationInfo().icon).setContentTitle("语流 · 离线听写")
                .setContentText(text).setVisibility(Notification.VISIBILITY_PRIVATE)
                .setContentIntent(home).setOngoing(true).setOnlyAlertOnce(true);
        if (press.recording()) n.addAction(new Notification.Action.Builder(null,"取消本段",command(CANCEL,2)).build());
        n.addAction(new Notification.Action.Builder(null,"关闭待命",command(STOP,1)).build());
        return n.build();
    }

    private void act(Press.Action a) {
        if (a == Press.Action.NONE) return;
        if (a == Press.Action.START) {
            if (!canRecord(this)) { shutdown("麦克风或悬浮窗权限已关闭"); return; }
            preview = ""; status = "正在开麦…";
            Utterance u = new Utterance(new Utterance.Listener() {
                public void ready() { main.post(() -> {
                    if (!closing && press.recording()) { status="正在听写"; render(false); }
                }); }
                public void partial(String s) { main.post(() -> {
                    if (!closing && press.recording()) {preview=s; render(true);}
                }); }
                public void finished(String result, String error) { main.post(() -> complete(result,error)); }
            });
            current=u;
            mic.execute(u::capture);
            engineThread.execute(() -> u.decode(model));
            main.postDelayed(limit, MAX_MS);
        } else {
            main.removeCallbacks(limit);
            current.end(a == Press.Action.CANCEL);
            status = a == Press.Action.CANCEL ? "已取消" : "正在收尾…";
        }
        render(false);
    }

    private void complete(String text, String error) {
        if (closing) return;
        boolean cancelled = status.equals("已取消");
        main.removeCallbacks(limit);
        press.end(true); current=null; preview="";
        if (!error.isEmpty()) status=error;
        else if (cancelled) status="本段已取消";
        else if (text.isEmpty()) status="没有听清，请重试";
        else { last=text;status="听写完成"; }
        if (!error.isEmpty() || text.isEmpty()) Toast.makeText(this,status,Toast.LENGTH_SHORT).show();
        render(!text.isEmpty() && !cancelled && error.isEmpty());
    }

    void down(long t) { if (loaded && (current==null || press.recording())) act(press.press(t)); }
    void up(long t) { act(press.release(t)); }
    void click() { down(SystemClock.uptimeMillis()); up(SystemClock.uptimeMillis()); }
    void cancel() { act(press.end(true)); }
    void copy() { if (current==null) Ui.copy(this,last); }

    private void render(boolean open) {
        if (closing || pad == null) return;
        boolean on = press.recording(), waiting = current!=null && !on;
        String button = !loaded ? "准备" : waiting ? "收尾" : on ? (status.equals("正在听写")?"停止":"开麦") : "听写";
        int color = !loaded || waiting ? Ui.MUTED : !on ? Ui.GREEN : status.equals("正在听写")?Ui.RED:Ui.AMBER;
        pad.show(button,color,status,current!=null?preview:last,current!=null,!last.isEmpty(),open);
        update();
        if (!status.equals(lastNotice)) {
            lastNotice=status;
            getSystemService(NotificationManager.class).notify(ID,notice(status));
        }
    }
    private String lastNotice = "";

    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        super.onConfigurationChanged(config); if (pad!=null) pad.fit();
    }

    private void dispose() {
        if (closing) return;
        closing=true; main.removeCallbacks(limit);
        if (current!=null) current.end(true);
        if (registered) unregisterReceiver(screen);
        if (pad!=null) pad.close();
        mic.shutdown();
        engineThread.execute(() -> { if (model!=null) { model.close();model=null; } });
        if (active==this) active=null;
        preview=""; stopForeground(STOP_FOREGROUND_REMOVE); update();
    }
    private void shutdown(String reason) {
        if (closing) return;
        status=reason; dispose(); stopSelf();
        if (!IDLE.equals(reason)) Toast.makeText(this,reason,Toast.LENGTH_LONG).show();
    }
    @Override public void onDestroy() {
        if (!closing) { status=IDLE; dispose(); }
        super.onDestroy();
    }
}
