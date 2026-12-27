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
        if (input == null || !Editors.allowed(info)) session = EditorSession.start(null, Editors::lost);
        else session = EditorSession.start(new Editors.LiveWriter() {
            private boolean current() {
                return input == getCurrentInputConnection() && getCurrentInputStarted()
                        && Editors.writable(VoiceKeyboard.this, info, getCurrentInputEditorInfo());
            }
            @Override public boolean compose(String text) { return current() && input.setComposingText(text, 1); }
            @Override public boolean submit(String text) { return current() && input.commitText(text, 1); }
            @Override public boolean allowCaption() { return current() && Editors.allowCaption(info); }
            @Override public void finishComposition() { if (current()) input.finishComposingText(); }
        }, Editors::lost, info.initialSelStart, info.initialSelEnd, true);
        DictationService.editorChanged(session == null);
    }

    @Override public void onUpdateSelection(int oldStart, int oldEnd, int start, int end, int cs, int ce) {
        super.onUpdateSelection(oldStart, oldEnd, start, end, cs, ce);
        if (session != null) session.selection(oldStart, oldEnd, start, end, cs, ce);
    }

    @Override public void onFinishInput() {
        if (session != null) session.finish();
        session = null;
        super.onFinishInput();
        DictationService.editorChanged(false);
    }

    @Override public View onCreateInputView() {
        TextView change = Ui.action(this, "切换输入法", v ->
                getSystemService(InputMethodManager.class).showInputMethodPicker());
        change.setMinHeight(Ui.dp(this, 48));
        return change;
    }
    @Override public boolean onEvaluateFullscreenMode() { return false; }
}
