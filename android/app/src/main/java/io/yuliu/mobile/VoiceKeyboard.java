package io.yuliu.mobile;

import android.inputmethodservice.InputMethodService;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputMethodManager;
import android.widget.TextView;

/** System IME alternative for Android 10–12 or when the accessibility bridge is disabled. */
public final class VoiceKeyboard extends InputMethodService {
    private EditorSession session;

    @Override public void onStartInput(EditorInfo info, boolean restarting) {
        super.onStartInput(info, restarting);
        InputConnection input = getCurrentInputConnection();
        session = EditorSession.start(input != null && Editors.allowed(info) ? text ->
                input == getCurrentInputConnection() && getCurrentInputStarted()
                && Editors.allowed(getCurrentInputEditorInfo()) && input.commitText(text, 1)
                : null, Editors::lost);
    }

    @Override public void onFinishInput() {
        if (session != null) session.finish();
        session = null;
        super.onFinishInput();
    }

    @Override public View onCreateInputView() {
        TextView change = Ui.action(this, "切换输入法", v ->
                getSystemService(InputMethodManager.class).showInputMethodPicker());
        change.setMinHeight(Ui.dp(this, 48));
        return change;
    }
    @Override public boolean onEvaluateFullscreenMode() { return false; }
}
