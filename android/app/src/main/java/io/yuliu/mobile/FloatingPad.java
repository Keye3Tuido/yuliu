package io.yuliu.mobile;

import android.content.*;
import android.graphics.*;
import android.util.DisplayMetrics;
import android.view.*;
import android.widget.*;
import static android.view.WindowManager.LayoutParams;

/** A non-focusable panel attached to the app overlay; the active editor keeps focus. */
final class FloatingPad {
    private final Context context;
    private final WindowManager wm;
    private final LayoutParams lp;
    private final FrameLayout root;
    private final LinearLayout panel;
    private final TextView key, title, caption, grip, copy, cancel;
    private final ScrollView viewport;
    private final DictationService owner;
    private boolean expanded;
    private int originX, originY;
    private float grabX, grabY;
    private boolean moved;

    FloatingPad(DictationService service) {
        context = owner = service;
        wm = service.getSystemService(WindowManager.class);
        lp = new LayoutParams(-2, -2, LayoutParams.TYPE_APPLICATION_OVERLAY,
                LayoutParams.FLAG_NOT_FOCUSABLE | LayoutParams.FLAG_NOT_TOUCH_MODAL | LayoutParams.FLAG_SECURE,
                PixelFormat.TRANSLUCENT);
        lp.gravity = Gravity.TOP | Gravity.START;
        lp.setTitle("语流听写");
        root = new FrameLayout(context);
        panel = new LinearLayout(context); panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(dp(14), dp(10), dp(14), dp(10));
        panel.setBackground(Ui.fill(context, 0xfffcfffe, 22)); panel.setElevation(dp(4));
        LinearLayout bar = new LinearLayout(context);
        grip = Ui.label(context, "⠿  听写结果", 14, Ui.MUTED, true);
        grip.setContentDescription("拖动面板"); grip.setOnTouchListener(this::drag);
        bar.addView(grip, new LinearLayout.LayoutParams(0, dp(42), 1));
        TextView fold = Ui.button(context,"收起",Ui.MINT,Ui.GREEN,v -> setExpanded(false));
        bar.addView(fold); panel.addView(bar);
        viewport = new ScrollView(context);
        caption = Ui.label(context,"",17,Ui.INK,false); caption.setPadding(0,dp(10),0,dp(12));
        viewport.addView(caption); panel.addView(viewport, new LinearLayout.LayoutParams(-1, dp(106)));
        LinearLayout actions = new LinearLayout(context);
        copy = Ui.button(context,"复制文字",Ui.GREEN,Color.WHITE,v -> { owner.copy(); setExpanded(false); });
        cancel = Ui.button(context,"取消本段",Ui.MINT,Ui.RED,v -> owner.cancel());
        actions.addView(copy, new LinearLayout.LayoutParams(-1, -2));
        actions.addView(cancel, new LinearLayout.LayoutParams(-1, -2));
        panel.addView(actions);
        LinearLayout rail = new LinearLayout(context); rail.setGravity(Gravity.CENTER_VERTICAL);
        title = Ui.label(context,"",13,Ui.MUTED,true); title.setPadding(dp(4),0,dp(4),0);
        title.setContentDescription("拖动悬浮球，点按查看结果");
        title.setGravity(Gravity.CENTER); title.setOnTouchListener(this::drag);
        title.setOnClickListener(v -> setExpanded(!expanded));
        key = Ui.button(context,"听写",Ui.GREEN,Color.WHITE,v -> owner.click());
        key.setPadding(0,0,0,0); key.setTextSize(15);
        key.setContentDescription("点按切换听写，按住说话，松开结束");
        key.setOnTouchListener((v,e) -> {
            switch(e.getActionMasked()) {
                case MotionEvent.ACTION_DOWN: owner.down(e.getEventTime()); break;
                case MotionEvent.ACTION_UP: owner.up(e.getEventTime()); break;
                case MotionEvent.ACTION_CANCEL: case MotionEvent.ACTION_POINTER_DOWN: owner.cancel(); break;
            }
            return true;
        });
        rail.setBackground(Ui.fill(context, 0xfffcfffe, 32));
        rail.setPadding(dp(4),dp(4),dp(4),dp(4));
        rail.addView(title, dp(58), dp(52)); rail.addView(key, dp(58), dp(54));
        FrameLayout.LayoutParams r = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM|Gravity.RIGHT);
        root.addView(rail,r);
        lp.x = Math.max(0, metrics().widthPixels-dp(139)); lp.y=metrics().heightPixels/3;
        wm.addView(root,lp);
    }

    private int dp(int n) {return Ui.dp(context,n);}
    private DisplayMetrics metrics() {return context.getResources().getDisplayMetrics();}

    private void setExpanded(boolean open) {
        if (open==expanded || !root.isAttachedToWindow()) return;
        int previousWidth = root.getWidth(), previousHeight = root.getHeight();
        if (open) {
            FrameLayout.LayoutParams p = new FrameLayout.LayoutParams(Math.min(dp(318),metrics().widthPixels-dp(16)), -2);
            p.bottomMargin = dp(68); root.addView(panel, p);
        } else root.removeView(panel);
        expanded = open;
        root.measure(View.MeasureSpec.makeMeasureSpec(metrics().widthPixels,View.MeasureSpec.AT_MOST),
                View.MeasureSpec.makeMeasureSpec(metrics().heightPixels,View.MeasureSpec.AT_MOST));
        move(lp.x+previousWidth-root.getMeasuredWidth(),lp.y+previousHeight-root.getMeasuredHeight());
    }

    private boolean drag(View v, MotionEvent e) {
        switch(e.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                grabX=e.getRawX(); grabY=e.getRawY(); originX=lp.x; originY=lp.y; moved=false; break;
            case MotionEvent.ACTION_MOVE:
                int dx=Math.round(e.getRawX()-grabX), dy=Math.round(e.getRawY()-grabY);
                if (Math.hypot(dx,dy)>ViewConfiguration.get(context).getScaledTouchSlop()) moved=true;
                if (moved) move(originX+dx, originY+dy); break;
            case MotionEvent.ACTION_UP: if (!moved) v.performClick(); break;
        }
        return true;
    }

    void move(int x, int y) {
        if (!root.isAttachedToWindow()) return;
        lp.x=Math.max(0,Math.min(x,metrics().widthPixels-root.getMeasuredWidth()));
        lp.y=Math.max(0,Math.min(y,metrics().heightPixels-root.getMeasuredHeight()-dp(36)));
        wm.updateViewLayout(root,lp);
    }

    void fit() { move(lp.x,lp.y); }

    void show(String label, int color, String hint, String text, boolean active, boolean hasResult, boolean reveal) {
        key.setText(label); key.setBackground(Ui.fill(context,color,30));
        title.setText(active?"听写中":hasResult?"看结果":"拖动");
        grip.setText("⠿  " + hint);
        caption.setText(text.isEmpty()?hint:text);
        viewport.post(()->viewport.fullScroll(View.FOCUS_DOWN));
        cancel.setVisibility(active ? View.VISIBLE : View.GONE);
        copy.setVisibility(active ? View.GONE : View.VISIBLE);
        copy.setEnabled(hasResult); copy.setAlpha(hasResult?1f:0.5f);
        if (reveal) setExpanded(true);
    }

    void close() { if (root.isAttachedToWindow()) wm.removeViewImmediate(root); }
}
