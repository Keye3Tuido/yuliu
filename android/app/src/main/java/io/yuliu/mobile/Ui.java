package io.yuliu.mobile;

import android.content.*;
import android.graphics.*;
import android.graphics.drawable.*;
import android.view.*;
import android.widget.*;

final class Ui {
    static final int PAPER = 0xfff4f7f5, INK = 0xff152c28, MUTED = 0xff506961,
            GREEN = 0xff00695a, MINT = 0xffdeefe9, RED = 0xffb32238, AMBER = 0xff99540a;

    static int dp(Context c, int n) { return Math.round(n * c.getResources().getDisplayMetrics().density); }

    static GradientDrawable fill(Context c, int color, int radius) {
        GradientDrawable b = new GradientDrawable();
        b.setColor(color); b.setCornerRadius(dp(c, radius));
        return b;
    }

    static TextView label(Context c, String s, int size, int color, boolean bold) {
        TextView v = new TextView(c);
        v.setText(s); v.setTextSize(size); v.setTextColor(color);
        v.setTypeface(Typeface.create("sans-serif", bold ? Typeface.BOLD : Typeface.NORMAL));
        v.setIncludeFontPadding(false); v.setGravity(Gravity.CENTER_VERTICAL);
        v.setLineSpacing(dp(c, 3), 1f);
        return v;
    }

    static TextView button(Context c, String s, int bg, int fg, View.OnClickListener onClick) {
        TextView v = label(c, s, 15, fg, true);
        v.setGravity(Gravity.CENTER); v.setClickable(true); v.setFocusable(true);
        v.setPadding(dp(c, 12), dp(c, 8), dp(c, 12), dp(c, 8));
        v.setMinHeight(dp(c, 48)); v.setBackground(fill(c, bg, 18));
        v.setOnClickListener(onClick);
        return v;
    }

    static void copy(Context c, String text) {
        if (text.isEmpty()) return;
        c.getSystemService(ClipboardManager.class).setPrimaryClip(ClipData.newPlainText("听写结果", text));
        if (android.os.Build.VERSION.SDK_INT < 33) Toast.makeText(c, "已复制", Toast.LENGTH_SHORT).show();
    }
}
