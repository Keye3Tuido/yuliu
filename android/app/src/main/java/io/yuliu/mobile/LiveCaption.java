package io.yuliu.mobile;

import android.graphics.PixelFormat;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;
import android.widget.TextView;

/** Non-interactive partial, or a short-lived explicit copy action without transcript text. */
final class LiveCaption {
    private final TextView line;
    private final WindowManager wm;
    private final WindowManager.LayoutParams lp;
    private boolean shown;

    LiveCaption(View anchor) {
        android.content.Context c=anchor.getContext();
        wm=c.getSystemService(WindowManager.class);
        line=Ui.label(c,"",15,Ui.TEXT,false);
        line.setSingleLine(); line.setEllipsize(TextUtils.TruncateAt.START);
        line.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
        line.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS);
        line.setBackground(Ui.fill(c,0xf5111a2d,18,Ui.BORDER2));
        int p=Ui.dp(c,8); line.setPadding(2*p,p,2*p,p);
        lp=new WindowManager.LayoutParams(-2,-2,WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_SECURE | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        if (android.os.Build.VERSION.SDK_INT>=30) lp.setFitInsetsTypes(0);
        lp.gravity=Gravity.TOP|Gravity.LEFT;
        lp.alpha=0.79f; // Stay under Android’s obscuring-opacity limit for touch pass-through.
    }

    void offerCopy(View anchor, Runnable action) {
        lp.flags &= ~WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        line.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_YES);
        line.setFilterTouchesWhenObscured(true);
        line.setOnClickListener(v -> action.run());
        show(anchor,"点按复制本段");
    }

    void show(View anchor,String text) {
        line.setText(text);
        place(anchor);
        if (!shown && anchor.isAttachedToWindow()) {
            try { wm.addView(line,lp); shown=true; }
            catch (RuntimeException unavailable) { line.setText(""); }
        }
    }
    void place(View anchor) {
        int[] at=new int[2]; anchor.getLocationOnScreen(at);
        int gap=Ui.dp(anchor.getContext(),8);
        int w=anchor.getResources().getDisplayMetrics().widthPixels;
        int right=at[0]+anchor.getWidth()+gap;
        boolean before=at[0]>w-right;
        line.setMaxWidth(Math.min(Ui.dp(anchor.getContext(),330),Math.max(1,(before?at[0]:w-right)-2*gap)));
        line.measure(0,0);
        lp.x=before ? at[0]-line.getMeasuredWidth()-gap : right;
        lp.y=Math.max(0,at[1]+(anchor.getHeight()-line.getMeasuredHeight())/2);
        if (shown) try { wm.updateViewLayout(line,lp); } catch (RuntimeException unavailable) { hide(); }
    }
    void hide() {
        line.setOnClickListener(null);
        line.setText("");
        if (!shown) return;
        shown=false;
        try { wm.removeViewImmediate(line); } catch (IllegalArgumentException detached) { /* already gone */ }
    }
}
