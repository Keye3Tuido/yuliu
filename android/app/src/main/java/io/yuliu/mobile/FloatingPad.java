package io.yuliu.mobile;

import android.content.Context;
import android.graphics.Insets;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.hardware.display.DisplayManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.DisplayMetrics;
import android.view.*;
import static android.view.WindowManager.LayoutParams;

/** A single, non-focusable overlay below the system IME. All callbacks run on main. */
final class FloatingPad {
    private final DictationService owner;
    private final WindowManager windows;
    private final LayoutParams params;
    private final PadIcon key;
    private final PadGesture gesture;
    private final PadBounds bounds = new PadBounds();
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable refit = this::fit;
    private final ViewTreeObserver.OnGlobalLayoutListener layout = this::requestFit;
    private final int[] location = new int[2];
    private int lastX = -1, lastY = -1;
    private Runnable hold;
    private float grabX, grabY;
    private int originX, originY;
    private long downTime;
    private boolean closed, recording;

    FloatingPad(DictationService service) {
        owner = service;
        Context context = service;
        if (Build.VERSION.SDK_INT >= 30) {
            Display display = service.getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
            context = service.createDisplayContext(display).createWindowContext(LayoutParams.TYPE_APPLICATION_OVERLAY, null);
        }
        windows = context.getSystemService(WindowManager.class);
        gesture = new PadGesture(ViewConfiguration.get(context).getScaledTouchSlop());
        key = new PadIcon(context);
        int size = Ui.dp(context, 56);
        params = new LayoutParams(size, size, LayoutParams.TYPE_APPLICATION_OVERLAY,
                LayoutParams.FLAG_NOT_FOCUSABLE | LayoutParams.FLAG_NOT_TOUCH_MODAL
                        | LayoutParams.FLAG_SECURE | LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        // Keep LayoutParams and our display-wide measurements in the same coordinate space.
        if (Build.VERSION.SDK_INT >= 30) params.setFitInsetsTypes(0);
        params.gravity = Gravity.TOP | Gravity.LEFT;
        key.setOnClickListener(v -> { if (!closed) owner.click(); });
        key.setOnTouchListener(this::touch);
        key.setOnApplyWindowInsetsListener((v, insets) -> { requestFit(); return insets; });
        key.getViewTreeObserver().addOnGlobalLayoutListener(layout);
        fit();
        windows.addView(key, params);
    }

    private void clearHold() {
        if (hold != null) main.removeCallbacks(hold);
        hold = null;
    }

    private void cancelTouch(boolean discardRecording) {
        clearHold();
        key.setPressed(false);
        PadGesture.Action action = gesture.cancel();
        if (discardRecording && action == PadGesture.Action.CANCEL) owner.cancel();
    }

    private void begin(MotionEvent event) {
        cancelTouch(true);
        if (closed) return;
        grabX = event.getRawX(); grabY = event.getRawY();
        originX = params.x; originY = params.y;
        downTime = event.getEventTime();
        boolean listening = owner.listening();
        long token = gesture.down(downTime, listening);
        key.setPressed(true);
        if (!listening) {
            hold = () -> {
                if (!closed && gesture.hold(token, SystemClock.uptimeMillis(), owner.listening())
                        == PadGesture.Action.HOLD) owner.down(downTime);
            };
            main.postAtTime(hold, downTime + Press.HOLD_MS);
        }
    }

    private boolean touch(View view, MotionEvent event) {
        if (closed) return true;
        int action = event.getActionMasked();
        if (action == MotionEvent.ACTION_DOWN) {
            begin(event);
        } else if (action == MotionEvent.ACTION_CANCEL || event.getPointerCount() != 1) {
            cancelTouch(true);
        } else if (gesture.active() && (action == MotionEvent.ACTION_MOVE || action == MotionEvent.ACTION_UP)) {
            long now = event.getEventTime();
            if (now < downTime) return true;
            float dx = event.getRawX() - grabX, dy = event.getRawY() - grabY;
            boolean up = action == MotionEvent.ACTION_UP;
            PadGesture.Action result = up ? gesture.up(downTime, now, dx, dy, owner.listening())
                    : gesture.move(downTime, dx, dy);
            if (up || result == PadGesture.Action.DRAG) { clearHold(); key.setPressed(false); }
            switch (result) {
                case DRAG:
                    bounds.drag(originX + Math.round(dx), originY + Math.round(dy));
                    position();
                    break;
                case CLICK: key.performClick(); break;
                case RELEASE: owner.up(now); break;
                case CANCEL: owner.cancel(); break;
                default: break;
            }
        }
        return true;
    }

    View anchor() { return key; }

    private void requestFit() {
        if (closed || main.hasCallbacks(refit)) return;
        main.post(refit);
    }

    void fit() {
        if (closed) return;
        Context context = key.getContext();
        int width, height, left, top, right, bottom;
        int ime = 0;
        boolean imeVisible = false;
        WindowInsets root = key.getRootWindowInsets();
        if (Build.VERSION.SDK_INT >= 30) {
            WindowMetrics metrics = windows.getCurrentWindowMetrics();
            width = metrics.getBounds().width(); height = metrics.getBounds().height();
            // Root insets can be clipped to the tiny overlay, not the height of the keyboard.
            WindowInsets insets = metrics.getWindowInsets();
            Insets bars = insets.getInsetsIgnoringVisibility(WindowInsets.Type.systemBars()
                    | WindowInsets.Type.displayCutout() | WindowInsets.Type.mandatorySystemGestures());
            left = bars.left; top = bars.top; right = bars.right; bottom = bars.bottom;
            ime = insets.getInsets(WindowInsets.Type.ime()).bottom;
            imeVisible = insets.isVisible(WindowInsets.Type.ime())
                    || (root != null && root.isVisible(WindowInsets.Type.ime()));
        } else {
            DisplayMetrics display = new DisplayMetrics();
            windows.getDefaultDisplay().getRealMetrics(display);
            width = display.widthPixels; height = display.heightPixels;
            Insets stable = root == null ? Insets.NONE : root.getStableInsets();
            left = stable.left; right = stable.right;
            top = Math.max(stable.top, Ui.dp(context, 24));
            bottom = Math.max(stable.bottom, Ui.dp(context, 36));
            DisplayCutout cutout = root == null ? null : root.getDisplayCutout();
            if (cutout != null) {
                left = Math.max(left, cutout.getSafeInsetLeft());
                top = Math.max(top, cutout.getSafeInsetTop());
                right = Math.max(right, cutout.getSafeInsetRight());
                bottom = Math.max(bottom, cutout.getSafeInsetBottom());
            }
        }
        int size = Ui.dp(context, 56);
        if (key.isAttachedToWindow()) {
            key.getLocationOnScreen(location);
            if (lastX != location[0] || lastY != location[1]) {
                lastX = location[0]; lastY = location[1];
                owner.padMoved();
            }
            Rect frame = new Rect();
            key.getWindowVisibleDisplayFrame(frame);
            // Ignore a view-sized frame or a stale frame from before rotation.
            if (frame.width() > width / 2 && frame.height() >= size && frame.right <= width && frame.bottom <= height) {
                left = Math.max(left, frame.left); top = Math.max(top, frame.top);
                right = Math.max(right, width - frame.right);
                int obscured = height - frame.bottom;
                // The built-in voice keyboard is shorter than the pad itself. Do not
                // misclassify it as a navigation bar or mask a measured IME inset.
                if (ime > bottom || obscured > bottom + Ui.dp(context, 24)) ime = Math.max(ime, obscured);
                else bottom = Math.max(bottom, obscured);
            }
        }
        bounds.fit(width, height, size, Ui.dp(context, 8), left, top, right, bottom, ime, imeVisible, active());
        position();
    }

    private void position() {
        int size = Ui.dp(key.getContext(), 56);
        if (params.x == bounds.x() && params.y == bounds.y() && params.width == size) return;
        params.x = bounds.x(); params.y = bounds.y(); params.width = params.height = size;
        if (key.isAttachedToWindow()) windows.updateViewLayout(key, params);
    }

    void show(HomeState state, boolean micReady, boolean failed) {
        if (closed) return;
        boolean recording=state==HomeState.LISTENING || state==HomeState.CLIPBOARD_LISTENING;
        if (!recording && (this.recording || gesture.holding())) cancelTouch(false);
        this.recording = recording;
        key.show(state.pad(active(),micReady),failed);
    }

    private boolean active() {
        return owner.clipboardMode() || owner.clipboardUtterance() || EditorSession.hasEditor();
    }

    void setPaused(boolean paused) {
        if (closed) return;
        cancelTouch(false);
        key.setVisibility(paused ? View.GONE : View.VISIBLE);
        if (!paused) requestFit();
    }

    void level(float normalized) { if (!closed) key.level(normalized); }

    void close() {
        if (closed) return;
        closed = true;
        cancelTouch(false);
        main.removeCallbacks(refit);
        key.stop();
        key.setOnApplyWindowInsetsListener(null);
        key.getViewTreeObserver().removeOnGlobalLayoutListener(layout);
        // addView may already have registered the window before the first attachment.
        try { windows.removeViewImmediate(key); }
        catch (IllegalArgumentException removed) { /* Overlay permission revoked. */ }
    }
}
