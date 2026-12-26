package io.yuliu.mobile;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.ColorMatrix;
import android.graphics.ColorMatrixColorFilter;
import android.graphics.Paint;
import android.os.SystemClock;
import android.widget.ImageView;

/** Draw only while the microphone is active or a transition is in progress. */
final class PadIcon extends ImageView {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final ColorMatrixColorFilter gray;
    private boolean busy, live, error, disabled;
    private float amplitude;

    PadIcon(Context context) {
        super(context);
        setImageResource(context.getApplicationInfo().icon);
        setScaleType(ScaleType.FIT_CENTER);
        paint.setStrokeCap(Paint.Cap.ROUND);
        ColorMatrix mono=new ColorMatrix();
        mono.setSaturation(0f);
        gray=new ColorMatrixColorFilter(mono);
    }

    void show(HomeState.Pad state, boolean failed) {
        disabled=state==HomeState.Pad.DISABLED;
        busy=state==HomeState.Pad.STARTING || state==HomeState.Pad.FINISHING;
        live=state==HomeState.Pad.RECORDING;
        error=failed && state==HomeState.Pad.READY;
        setAlpha(disabled ? 0.5f : 1f);
        setColorFilter(disabled ? gray : null);
        if (!live) amplitude=0f;
        setContentDescription(disabled ? "请先点选可输入的文本框" : live ? "停止听写" :
                state==HomeState.Pad.FINISHING ? "正在收尾" : busy ? "正在准备" :
                error ? "听写未成功，点按重试" : "开始听写");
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
        paint.setColor(disabled ? 0xff464646 : isPressed() ? Ui.PANEL2 : Ui.INSET);
        canvas.drawCircle(0, 0, 25, paint);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(error || isPressed() ? 2f : 1f);
        paint.setColor(disabled ? 0xff888888 : error ? 0xffff7287 : isPressed() ? Ui.TEXT : 0xff425373);
        canvas.drawCircle(0, 0, 24.5f, paint);
        long now=SystemClock.uptimeMillis();
        if (live) {
            float phase=(now % 1100L)/1100f;
            for (int i=0;i<2;i++) {
                float wave=(phase+i*0.5f)%1f;
                paint.setColor(0xff4afa99);
                paint.setAlpha((int)((1f-wave)*220));
                paint.setStrokeWidth(1.5f+amplitude);
                canvas.drawCircle(0,0,18f+8f*wave,paint);
            }
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(0xff32de83);
            canvas.drawCircle(0,0,18f+amplitude*2f,paint);
            paint.setColor(0xff073e27);
            paint.setStrokeWidth(3f);
            for (int i=0;i<4;i++) {
                float pulse=(float)Math.sin(now%800L*Math.PI/400+i*1.5);
                bar(canvas,-9+6*i,3f+(i%2)*2f+1.6f*pulse+amplitude*(4+i));
            }
        } else {
            if (busy) {
                paint.setStrokeWidth(3f);
                paint.setColor(0x5543e59a);
                canvas.drawCircle(0,0,24,paint);
                paint.setColor(0xff43e59a);
                canvas.drawArc(-24,-24,24,24,(now%900L)*0.4f,108,false,paint);
            }
            float size=busy ? 39f : 50f;
            canvas.scale(size/getWidth(),size/getHeight());
            canvas.translate(-getWidth() / 2f, -getHeight() / 2f);
            super.onDraw(canvas);
        }
        if ((live || busy) && isShown()) postInvalidateOnAnimation();
        canvas.restoreToCount(save);
    }

    private void bar(Canvas canvas, float x, float halfHeight) {
        canvas.drawLine(x, -halfHeight, x, halfHeight, paint);
    }
}
