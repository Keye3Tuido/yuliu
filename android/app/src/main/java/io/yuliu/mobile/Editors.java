package io.yuliu.mobile;

import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.inputmethod.EditorInfo;

/** Use metadata only: never request text, selection contents, or window nodes. */
final class Editors {
    abstract static class LiveWriter implements EditorSession.Writer {
        private final Handler main = new Handler(Looper.getMainLooper());
        @Override public void after(long millis, Runnable timeout) { main.postDelayed(timeout, millis); }
    }

    static boolean writable(Context context, EditorInfo original, EditorInfo current) {
        return original == current && allowed(current) && DictationService.active != null
                && DictationService.canRecord(context)
                && !DictationService.active.locked();
    }

    static boolean allowCaption(EditorInfo info) {
        return allowed(info) && (info.imeOptions & EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING) == 0
                && (info.inputType & InputType.TYPE_MASK_CLASS) == InputType.TYPE_CLASS_TEXT;
    }

    static boolean allowed(EditorInfo info) {
        if (info == null || info.packageName == null || info.packageName.isEmpty()) return false;
        return accepts(info.inputType);
    }

    static boolean accepts(int type) {
        int variation = type & InputType.TYPE_MASK_VARIATION;
        switch (type & InputType.TYPE_MASK_CLASS) {
            case InputType.TYPE_CLASS_TEXT:
                return variation != InputType.TYPE_TEXT_VARIATION_PASSWORD
                        && variation != InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
                        && variation != InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD;
            case InputType.TYPE_CLASS_NUMBER:
                return variation != InputType.TYPE_NUMBER_VARIATION_PASSWORD;
            case InputType.TYPE_CLASS_PHONE:
            case InputType.TYPE_CLASS_DATETIME:
                return true;
            default: return true;  // focus exists; do not add an input-type whitelist
        }
    }

    static void lost() {
        if (DictationService.active != null) DictationService.active.focusLost();
    }
}
