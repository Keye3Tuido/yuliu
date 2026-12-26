package io.yuliu.mobile;

import android.text.InputType;
import android.view.inputmethod.EditorInfo;

/** Use metadata only: never request text, selection contents, or window nodes. */
final class Editors {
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
            default: return false;
        }
    }

    static void lost() {
        if (DictationService.active != null) DictationService.active.focusLost();
    }
}
