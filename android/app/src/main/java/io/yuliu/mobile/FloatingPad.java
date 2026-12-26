package io.yuliu.mobile;

import android.graphics.PixelFormat;
import android.view.*;
import android.widget.ImageView;
import static android.view.WindowManager.LayoutParams;

/** The entire non-focusable window is one draggable desktop logo. */
final class FloatingPad {
    private final DictationService owner;
    private final WindowManager windows;
    private final LayoutParams params;
    private final ImageView key;
    private final int slop;
    private float grabX, grabY;
    private int originX, originY;
    private boolean dragging, began;

    FloatingPad(DictationService service) {
        owner = service;
        windows = service.getSystemService(WindowManager.class);
        slop = ViewConfiguration.get(service).getScaledTouchSlop();
        key = Ui.logo(service);
        int size = Ui.dp(service, 64);
        params = new LayoutParams(size, size, LayoutParams.TYPE_APPLICATION_OVERLAY,
                LayoutParams.FLAG_NOT_FOCUSABLE | LayoutParams.FLAG_NOT_TOUCH_MODAL | LayoutParams.FLAG_SECURE,
                PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.LEFT;
        params.x = service.getResources().getDisplayMetrics().widthPixels - size - Ui.dp(service, 16);
        params.y = service.getResources().getDisplayMetrics().heightPixels / 3;
        key.setOnClickListener(v -> owner.click());
        key.setOnTouchListener(this::touch);
        windows.addView(key, params);
    }

    private boolean touch(View view, MotionEvent e) {
        switch (e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                grabX = e.getRawX(); grabY = e.getRawY();
                originX = params.x; originY = params.y; dragging = false;
                began = !owner.listening();
                if (began) owner.down(e.getEventTime());
                break;
            case MotionEvent.ACTION_MOVE:
                int dx = Math.round(e.getRawX() - grabX), dy = Math.round(e.getRawY() - grabY);
                if (!dragging && Math.hypot(dx, dy) > slop) {
                    dragging = true;
                    if (began) owner.cancel();
                }
                if (dragging) move(originX + dx, originY + dy);
                break;
            case MotionEvent.ACTION_UP:
                if (!dragging) {
                    if (began) owner.up(e.getEventTime());
                    else if (owner.listening()) owner.down(e.getEventTime());
                }
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
            case MotionEvent.ACTION_CANCEL:
                dragging = true; owner.cancel(); break;
        }
        return true;
    }

    private void move(int x, int y) {
        if (!key.isAttachedToWindow()) return;
        android.util.DisplayMetrics m = owner.getResources().getDisplayMetrics();
        params.x = Math.max(0, Math.min(x, m.widthPixels - params.width));
        params.y = Math.max(0, Math.min(y, m.heightPixels - params.height - Ui.dp(owner, 36)));
        windows.updateViewLayout(key, params);
    }

    void fit() { move(params.x, params.y); }

    void show(boolean waiting, boolean recording, boolean ready, boolean failed) {
        key.setContentDescription(waiting ? "正在准备" : recording ? "停止听写" : "开始听写");
        key.setAlpha(waiting ? 0.46f : 1f);
        key.setBackground(Ui.fill(owner, 0x00000000, 32, failed ? 0xffff677d :
                !recording ? 0 : ready ? Ui.ACCENT : 0xff9784ff));
    }

    void close() { if (key.isAttachedToWindow()) windows.removeViewImmediate(key); }
}
