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
    static boolean starting, modelFailed;
    static String status = IDLE;
    static Runnable refresh;
    private final Handler main = new Handler(Looper.getMainLooper());
    private static final ExecutorService engineThread = Executors.newSingleThreadExecutor();
    private final ExecutorService mic = Executors.newSingleThreadExecutor();
    private final Press press = new Press();
    private final Runnable limit = () -> act(press.end(false));
    private FloatingPad pad;
    private LiveCaption caption;
    private final Runnable checkEditor = () -> {
        if (listening() && !EditorSession.hasEditor()) cancel();
    };
    private long session;
    private Engines model;
    private Utterance current;
    private EditorSession.Stream destination;
    private boolean abandoned;
    private boolean closing, loaded, registered;
    private boolean paused;
    private boolean clipboardUtterance;
    private PadNotice notice;
    private int wakeChecks;
    private final Runnable wakeCheck = this::restoreStandby;
    private final BroadcastReceiver screen = new BroadcastReceiver() {
        @Override public void onReceive(Context c, Intent i) {
            if (closing || pad == null) return;
            if (Intent.ACTION_SCREEN_OFF.equals(i.getAction())) {
                main.removeCallbacks(wakeCheck);
                paused = true;
                EditorSession.discardPending();
                clearCaption();
                clearNotice();
                pad.setPaused(true);
                cancel();
                render();
            } else if (paused) {
                wakeChecks = 6;
                restoreStandby();
            }
        }
    };

    void restoreStandby() {
        if (!paused || closing || pad == null) return;
        main.removeCallbacks(wakeCheck);
        // SCREEN_ON / USER_PRESENT can precede the keyguard state change.
        if (!unlocked()) {
            if (wakeChecks > 0 && getSystemService(PowerManager.class).isInteractive()) {
                wakeChecks--;
                main.postDelayed(wakeCheck, 250);
            }
            return;
        }
        if (!canRecord(this)) { shutdown("麦克风或悬浮窗权限已关闭"); return; }
        paused = false;
        pad.setPaused(false);
        if (loaded && current == null) status = "已待命 · 麦克风关闭";
        render();
    }

    static void update() { if (refresh != null) refresh.run(); }
    static void editorChanged(boolean rejected) {
        if (active!=null && active.pad!=null) {
            active.clearCaption();
            if (active.listening() && active.destination != null) {
                if (rejected) active.cancel();
                else if (active.destination.attach()) active.main.removeCallbacks(active.checkEditor);
            }
            active.pad.fit();
            active.render();
        }
    }
    void padMoved() {
        if (pad == null) return;
        if (caption != null) caption.place(pad.anchor());
        if (notice != null) notice.place(pad.anchor());
    }

    private void clearCaption() { if (caption!=null) { caption.hide(); caption=null; } }
    private void clearNotice() { if (notice!=null) { notice.hide(); notice=null; } }
    private void showNotice(String text) {
        if (pad==null || closing) return;
        if (notice==null) notice=new PadNotice(pad.anchor());
        notice.show(pad.anchor(),text);
    }

    /** Android 13+ direct input unavailable: fall back to copying the final text. */
    boolean clipboardMode() { return Build.VERSION.SDK_INT >= 33 && !DirectInput.connected; }
    boolean clipboardUtterance() { return clipboardUtterance; }
    static boolean canRecord(Context c) {
        return c.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
                && Settings.canDrawOverlays(c);
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public int onStartCommand(Intent intent, int flags, int id) {
        starting=false;
        String action = intent == null ? STOP : intent.getAction();
        if (STOP.equals(action)) shutdown(IDLE);
        else if (CANCEL.equals(action)) cancel();
        else if (pad == null && !closing) prepare();
        return START_NOT_STICKY;
    }

    private void prepare() {
        try {
            if (!canRecord(this) || !unlocked()) {
                shutdown("请先解锁并允许麦克风和悬浮窗"); return;
            }
            NotificationManager nm = getSystemService(NotificationManager.class);
            nm.createNotificationChannel(new NotificationChannel(CHANNEL,"语音听写",NotificationManager.IMPORTANCE_LOW));
            // Android 14 checks while-in-use permission at creation. Start from visible UI.
            startForeground(ID, notice("准备模型"), ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE);
            if (ModelFiles.running!=null) { shutdown("请先等模型准备完成"); return; }
            active = this; modelFailed=false; status = "正在加载语音识别模型，请稍候…";
            IntentFilter filter = new IntentFilter(Intent.ACTION_SCREEN_OFF);
            filter.addAction(Intent.ACTION_SCREEN_ON);
            filter.addAction(Intent.ACTION_USER_PRESENT);
            registerReceiver(screen, filter); registered = true;
            pad = new FloatingPad(this); render();
            engineThread.execute(() -> {
                try {
                    model = new Engines(this,stage->main.post(()->{
                        if (!closing) { status=stage; render(); }
                    }));
                    main.post(() -> {
                        if (closing) return;
                        loaded = true;
                        status = model.secondaryFailed ? "五语模型不可用 · 使用 X-ASR"
                                : model.fallback ? "修正不可用 · 使用识别原文" : "已待命 · 麦克风关闭";
                        render();
                    });
                } catch (Exception | LinkageError e) {
                    main.post(() -> {
                        if (closing) return;
                        modelFailed=true;
                        shutdown("识别模型未准备好，请检查存储空间或在「模型与修正」切换模型");
                    });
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
            clearNotice();
            main.removeCallbacks(checkEditor);
            clipboardUtterance = clipboardMode();
            if (clipboardUtterance) {
                destination = null;
                if (locked()) {
                    clipboardUtterance = false;
                    press.end(true);
                    status = "请先解锁后再听写";
                    render();
                    return;
                }
            } else {
                destination = new EditorSession.Stream();
                if (!destination.attach() || locked()) {
                    if (destination != null) destination.cancel();
                    destination = null;
                    press.end(true);
                    status = "请先点选可编辑的非密码输入框，并确认输入服务已连接";
                    render();
                    return;
                }
            }
            abandoned = false;
            status = "正在开麦…";
            long id=++session;
            Utterance u = new Utterance(new Utterance.Listener() {
                public void ready() { main.post(() -> {
                    if (id==session && !closing && press.recording()) { status = "正在听写"; render(); }
                }); }
                public void level(float value) { main.post(()->{
                    if (id==session && !closing && press.recording()) pad.level(value);
                }); }
                public void preview(String text) { main.post(()->showPartial(id,text)); }
                public void finished(String result, String error) { main.post(() -> {
                    if (id==session) complete(result,error);
                }); }
            });
            current = u;
            mic.execute(u::capture);
            engineThread.execute(() -> u.decode(model));
            main.postDelayed(limit, MAX_MS);
        } else {
            main.removeCallbacks(limit);
            abandoned = action == Press.Action.CANCEL;
            if (abandoned) { clearCaption(); clearNotice(); if (destination != null) destination.cancel(); }
            current.end(abandoned);
            status = abandoned ? "已取消" : "正在收尾…";
        }
        render();
    }

    private void showPartial(long id,String text) {
        if (id!=session || closing || abandoned || current==null) return;
        if (locked() || !canRecord(this)) {
            if (!clipboardUtterance) EditorSession.discardPending();
            cancel();
            return;
        }
        try {
            if (clipboardUtterance) {
                if (text.isEmpty()) { clearCaption(); return; }
                if (caption==null) caption=new LiveCaption(pad.anchor());
                caption.show(pad.anchor(),text);
                return;
            }
            if (destination==null) return;
            text = destination.preview(text);
            if (text.isEmpty() || abandoned || closing) { clearCaption(); return; }
            if (caption==null) caption=new LiveCaption(pad.anchor());
            caption.show(pad.anchor(),text);
        } catch (RuntimeException unavailable) { cancel(); }
    }

    private boolean unlocked() {
        return getSystemService(PowerManager.class).isInteractive()
                && !getSystemService(KeyguardManager.class).isKeyguardLocked();
    }
    boolean locked() { return paused || !unlocked(); }

    void focusLost() {
        if (current == null || closing || abandoned) return;
        if (clipboardUtterance) return;
        clearCaption();
        destination.detach();
        if (!listening()) return; // Never follow a moved caret during finalization.
        main.removeCallbacks(checkEditor);
        // Android commonly sends finish and start as two separate callbacks.
        if (!destination.attach()) main.postDelayed(checkEditor, 200);
    }

    private void complete(String text, String error) {
        if (closing) return;
        clearCaption();
        clearNotice();
        main.removeCallbacks(limit);
        press.end(true);
        boolean clipboard = clipboardUtterance;
        clipboardUtterance = false;
        current = null;
        main.removeCallbacks(checkEditor);
        EditorSession.Stream target = destination;
        destination = null;
        try {
            if (abandoned) status = "已取消";
            else if (!error.isEmpty()) status = error;
            else if (text.isEmpty()) status = "没有听清，请重试";
            else if (locked() || !canRecord(this)) {
                if (!clipboard) EditorSession.discardPending();
                status = "未解锁或权限已关闭，本段未写入";
            } else if (clipboard) {
                if (copyToClipboard(text)) {
                    status = "内容已录入剪贴板";
                    showNotice("内容已录入剪贴板");
                } else status = "未能写入剪贴板，请重试";
            } else if (!target.send(text, () -> {
                status = "未确认最终写入，输入框可能保留预览";
                render();
            })) status = "未确认最终写入，输入框可能保留预览";
            else if (model.secondaryFailed) status = "五语复核不可用 · 使用 X-ASR";
            else status = model.fallback ? "部分片段修正未通过，已保留原文" : "待命";
        } catch (RuntimeException unavailable) {
            status = "未确认最终写入，输入框可能保留预览";
        } finally {
            if (target != null) target.cancel();
        }
        render();
    }

    private boolean copyToClipboard(String text) {
        try {
            ClipboardManager clipboard = getSystemService(ClipboardManager.class);
            if (clipboard == null) return false;
            ClipData clip = ClipData.newPlainText("语流听写", text);
            if (Build.VERSION.SDK_INT >= 33) {
                PersistableBundle extras = new PersistableBundle();
                extras.putBoolean(ClipDescription.EXTRA_IS_SENSITIVE, true);
                clip.getDescription().setExtras(extras);
            }
            clipboard.setPrimaryClip(clip);
            return true;
        } catch (RuntimeException unavailable) { return false; }
    }

    boolean isLoaded() { return loaded; }
    HomeState homeState() {
        if (!loaded) return HomeState.LOADING;
        if (press.recording()) return HomeState.LISTENING;
        return current==null ? HomeState.READY : HomeState.FINISHING;
    }
    boolean listening() { return press.recording(); }
    void down(long t) {
        if (closing || locked()) return;
        if (!loaded) { Toast.makeText(this,"模型还没准备好。"+status,Toast.LENGTH_SHORT).show(); return; }
        if (current == null || press.recording()) act(press.press(t));
    }
    void up(long t) { act(press.release(t)); }
    void click() { down(SystemClock.uptimeMillis()); up(SystemClock.uptimeMillis()); }
    void cancel() {
        main.removeCallbacks(checkEditor);
        if (current == null) return;
        clearCaption();
        clearNotice();
        if (press.recording()) act(press.end(true));
        else {
            abandoned = true;
            if (destination != null) destination.cancel();
            current.end(true);
        }
    }

    private void render() {
        if (closing || pad == null) return;
        pad.show(homeState(), status.equals("正在听写"),
                status.contains("输入框") || status.contains("没有听清")
                        || status.contains("失败") || status.contains("麦克风不可用") || status.contains("无法启动麦克风"));
        update();
        String visible = paused ? "锁屏暂停 · 解锁后恢复待命" : status;
        if (!visible.equals(lastNotice)) {
            lastNotice = visible;
            getSystemService(NotificationManager.class).notify(ID, notice(visible));
        }
    }
    private String lastNotice = "";

    @Override public void onConfigurationChanged(android.content.res.Configuration config) {
        super.onConfigurationChanged(config); if (pad!=null) pad.fit();
    }

    private void dispose() {
        if (closing) return;
        closing=true; main.removeCallbacks(limit);
        main.removeCallbacks(wakeCheck);
        if (current!=null) current.end(true);
        if (active == this) EditorSession.discardPending();
        destination = null;
        clipboardUtterance = false;
        main.removeCallbacks(checkEditor);
        if (registered) unregisterReceiver(screen);
        clearCaption();
        clearNotice();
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
