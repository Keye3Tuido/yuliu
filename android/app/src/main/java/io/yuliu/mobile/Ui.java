package io.yuliu.mobile;

import android.content.Context;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.*;

/** Mirrors the desktop palette and uses the packaged desktop icon. */
final class Ui {
    static final int BG = 0xff090E1A;
    static final int SIDEBAR = 0xff080E1B;
    static final int PANEL = 0xff111A2D;
    static final int PANEL2 = 0xff16233A;
    static final int INSET = 0xff0B1425;
    static final int BORDER = 0xff20304A;
    static final int BORDER2 = 0xff2B3F5D;
    static final int TEXT = 0xffF2F7FF;
    static final int MUTED = 0xff98A9C4;
    static final int DIM = 0xff697B96;
    static final int ACCENT = 0xff63E4FF;
    static final int ACCENT_DARK = 0xff04151F;

    static int dp(Context c, int n) { return Math.round(c.getResources().getDisplayMetrics().density * n); }
    static GradientDrawable fill(Context c, int color, int radius, int stroke) {
        GradientDrawable g = new GradientDrawable();
        g.setColor(color); g.setCornerRadius(dp(c, radius));
        if (stroke != 0) g.setStroke(dp(c, 1), stroke);
        return g;
    }

    static ImageView logo(Context c) {
        ImageView icon = new ImageView(c);
        icon.setImageResource(c.getApplicationInfo().icon);
        icon.setScaleType(ImageView.ScaleType.FIT_CENTER);
        return icon;
    }

    static TextView label(Context c, String value, int size, int color, boolean bold) {
        TextView t = new TextView(c);
        t.setText(value); t.setTextSize(size); t.setTextColor(color);
        if (bold) t.setTypeface(Typeface.DEFAULT_BOLD);
        t.setLineSpacing(dp(c, 2), 1f);
        return t;
    }

    static TextView action(Context c, String label, View.OnClickListener listener) {
        TextView v = label(c, label, 14, TEXT, true);
        v.setBackground(fill(c, PANEL2, 10, BORDER2));
        v.setPadding(dp(c, 14), dp(c, 9), dp(c, 14), dp(c, 9));
        v.setGravity(Gravity.CENTER); v.setMinHeight(dp(c, 44));
        v.setFocusable(true); v.setOnClickListener(listener);
        return v;
    }
}
