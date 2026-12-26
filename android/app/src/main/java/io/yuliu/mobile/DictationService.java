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
    static String status = IDLE;
    static Runnable refresh;
    private final Handler main = new Handler(Looper.getMainLooper());
    private static final ExecutorService engineThread = Executors.newSingleThreadExecutor();
    private final ExecutorService mic = Executors.newSingleThreadExecutor();
    private final Press press = new Press();
    private final Runnable limit = () -> act(press.end(false));
    private FloatingPad pad;
    private Engines model;
    private Utterance current;
    private EditorSession destination;
    private boolean abandoned;
    private boolean closing, loaded, registered;
    private final BroadcastReceiver screen = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) { shutdown("锁屏已停止，请重新开启"); }
    };

    static void update() { if (refresh != null) refresh.run(); }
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
            nm.createNotificationChannel(new NotificationChannel(CHANNEL,"语音听写",NotificationManager.IMPORTANCE_LOW));
            // Android 14 checks while-in-use permission at creation. Start from visible UI.
            startForeground(ID, notice("准备模型"), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            if (ModelFiles.running!=null) { shutdown("请先等模型准备完成"); return; }
            active = this; status = "准备模型…";
            registerReceiver(screen, new IntentFilter(Intent.ACTION_SCREEN_OFF)); registered = true;
            pad = new FloatingPad(this); render();
            engineThread.execute(() -> {
                try {
                    model = new Engines(this);
                    main.post(() -> {
                        if (closing) return;
                        loaded = true; status = model.fallback ? "修正不可用 · 使用识别原文" : "已待命 · 麦克风关闭"; render();
                    });
                } catch (Exception | LinkageError e) {
                    main.post(() -> shutdown("模型加载失败，请检查所选文件或服务配置"));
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
                .setSmallIcon(getResources().getIdentifier("wave", "drawable", getPackageName())).setContentTitle("语流 · 离线听写")
                .setContentText(text).setVisibility(Notification.VISIBILITY_PRIVATE)
                .setContentIntent(home).setOngoing(true).setOnlyAlertOnce(true);
        if (press.recording()) n.addAction(new Notification.Action.Builder(null,"取消本段",command(CANCEL,2)).build());
        n.addAction(new Notification.Action.Builder(null,"关闭待命",command(STOP,1)).build());
        return n.build();
    }

    private void act(Press.Action action) {
        if (action == Press.Action.NONE) return;
        if (action == Press.Action.START) {
            if (!canRecord(this)) { shutdown("麦克风或悬浮窗权限已关闭"); return; }
            destination = EditorSession.begin();
            if (destination == null || locked()) {
                if (destination != null) destination.cancel();
                destination = null;
                press.end(true);
                status = "请先点选可编辑的非密码输入框，并启用直接输入或语流输入法";
                render();
                return;
            }
            abandoned = false;
            status = "正在开麦…";
            Utterance u = new Utterance(new Utterance.Listener() {
                public void ready() { main.post(() -> {
                    if (!closing && press.recording()) { status = "正在听写"; render(); }
                }); }
                public void finished(String result, String error) { main.post(() -> complete(result, error)); }
            });
            current = u;
            mic.execute(u::capture);
            engineThread.execute(() -> u.decode(model));
            main.postDelayed(limit, MAX_MS);
        } else {
            main.removeCallbacks(limit);
            abandoned = action == Press.Action.CANCEL;
            if (abandoned) destination.cancel();
            current.end(abandoned);
            status = abandoned ? "已取消" : "正在收尾…";
        }
        render();
    }

    private boolean locked() { return getSystemService(KeyguardManager.class).isKeyguardLocked(); }

    void focusLost() {
        if (current == null || closing) return;
        cancel();
        status = "输入框已切换，本段已取消";
        render();
    }

    private void complete(String text, String error) {
        if (closing) return;
        main.removeCallbacks(limit);
        press.end(true);
        current = null;
        EditorSession target = destination;
        destination = null;
        try {
            if (abandoned) status = "已取消";
            else if (!error.isEmpty()) status = error;
            else if (text.isEmpty()) status = "没有听清，请重试";
            else if (locked() || !canRecord(this) || !target.send(text)) status = "输入框不可用，本段未写入";
            else status = model.fallback ? "修正未通过，已写入识别原文" : "待命";
        } catch (RuntimeException unavailable) {
            status = "输入框不可用，本段未写入";
        } finally {
            target.cancel();
        }
        render();
    }

    boolean isLoaded() { return loaded; }
    boolean listening() { return press.recording(); }
    void down(long t) { if (loaded && (current == null || press.recording())) act(press.press(t)); }
    void up(long t) { act(press.release(t)); }
    void click() { down(SystemClock.uptimeMillis()); up(SystemClock.uptimeMillis()); }
    void cancel() {
        if (current == null) return;
        if (press.recording()) act(press.end(true));
        else {
            abandoned = true;
            destination.cancel();
            current.end(true);
        }
    }

    private void render() {
        if (closing || pad == null) return;
        pad.show(!loaded || (current != null && !press.recording()), press.recording(),
                status.equals("正在听写"), status.contains("输入框") || status.contains("没有听清"));
        update();
        if (!status.equals(lastNotice)) {
            lastNotice = status;
            getSystemService(NotificationManager.class).notify(ID, notice(status));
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
        if (destination != null) destination.cancel();
        if (registered) unregisterReceiver(screen);
        if (pad!=null) pad.close();
        mic.shutdown();
        engineThread.execute(() -> { if (model!=null) { model.close();model=null; } });
        if (active==this) active=null;
        stopForeground(STOP_FOREGROUND_REMOVE); update();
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
