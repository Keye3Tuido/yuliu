package io.yuliu.mobile;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Shader;
import android.os.SystemClock;
import android.widget.ImageView;

/** One touch target. Only an indeterminate operation needs a frame clock. */
final class PadIcon extends ImageView {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final LinearGradient spectrum = new LinearGradient(-18, -18, 16, 18,
            Ui.ACCENT, 0xff9076ff, Shader.TileMode.CLAMP);
    private boolean busy, live, error;
    private float amplitude;

    PadIcon(Context context) {
        super(context);
        setImageResource(context.getApplicationInfo().icon);
        setScaleType(ScaleType.FIT_CENTER);
        paint.setStrokeCap(Paint.Cap.ROUND);
    }

    void show(boolean waiting, boolean recording, boolean ready, boolean failed) {
        busy = waiting || (recording && !ready);
        live = recording && ready;
        error = failed;
        if (!live) amplitude = 0f;
        setContentDescription(recording ? "停止听写" : waiting ? "正在处理" :
                failed ? "听写未成功，点按重试" : "开始听写");
        invalidate();
    }

    void level(float value) {
        if (!live || !Float.isFinite(value)) return;
        value = Math.max(0f, Math.min(value, 1f));
        amplitude += (value - amplitude) * (value > amplitude ? 0.75f : 0.45f);
        invalidate();
    }

    void stop() { busy = live = false; }

    @Override protected void drawableStateChanged() {
        super.drawableStateChanged();
        invalidate();
    }

    @Override protected void onDraw(Canvas canvas) {
        // All geometry uses a 56-unit square, independent of display density.
        int save = canvas.save();
        canvas.translate(getWidth() / 2f, getHeight() / 2f);
        float scale = getWidth() / 56f * (isPressed() ? 0.92f : 1f);
        canvas.scale(scale, scale);
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(0x40030916);
        canvas.drawCircle(0, 1, 26, paint);
        paint.setColor(isPressed() ? Ui.PANEL2 : Ui.INSET);
        canvas.drawCircle(0, 0, 25, paint);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(error || isPressed() ? 2f : 1f);
        paint.setColor(error ? 0xffff7287 : isPressed() ? Ui.TEXT : 0xff425373);
        canvas.drawCircle(0, 0, 24.5f, paint);
        if (busy) {
            float angle = (SystemClock.uptimeMillis() % 1100L) * (360f / 1100f);
            paint.setColor(Ui.ACCENT);
            paint.setStrokeWidth(2.5f);
            canvas.drawArc(-24, -24, 24, 24, angle, 112, false, paint);
            if (isAttachedToWindow()) postInvalidateOnAnimation();
        }
        if (live) {
            paint.setColor(Ui.ACCENT);
            paint.setStrokeWidth(1f + amplitude * 2f);
            canvas.drawCircle(0, 0, 23f, paint);
            paint.setStyle(Paint.Style.FILL);
            paint.setShader(spectrum);
            canvas.drawCircle(0, 0, 18f + 2f * amplitude, paint);
            paint.setShader(null);
            paint.setColor(Ui.ACCENT_DARK);
            paint.setStrokeWidth(3.1f);
            bar(canvas, -9, 2f + 3f * amplitude);
            bar(canvas, -3, 4f + 7f * amplitude);
            bar(canvas,  3, 3f + 5f * amplitude);
            bar(canvas,  9, 5f + 7f * amplitude);
        } else {
            // Keep the actual launcher mark at rest, including its original gradient.
            canvas.scale(50f / getWidth(), 50f / getHeight());
            canvas.translate(-getWidth() / 2f, -getHeight() / 2f);
            super.onDraw(canvas);
        }
        canvas.restoreToCount(save);
    }

    private void bar(Canvas canvas, float x, float halfHeight) {
        canvas.drawLine(x, -halfHeight, x, halfHeight, paint);
    }
}
