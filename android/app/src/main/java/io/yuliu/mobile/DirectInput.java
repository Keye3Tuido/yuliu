package io.yuliu.mobile;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.InputMethod;
import android.content.Intent;
import android.view.accessibility.AccessibilityEvent;
import android.view.inputmethod.EditorInfo;

/** Android 13+: keep the user’s keyboard. No accessibility event subscription or node access. */
public final class DirectInput extends AccessibilityService {
    static boolean connected;
    private EditorSession session;

    @Override protected void onServiceConnected() {
        super.onServiceConnected();
        connected = getInputMethod() != null;
        DictationService.update();
    }

    @Override public InputMethod onCreateInputMethod() {
        return new InputMethod(this) {
            @Override public void onStartInput(EditorInfo info, boolean restarting) {
                super.onStartInput(info, restarting);
                if (!Editors.allowed(info) || getCurrentInputConnection() == null) {
                    session = EditorSession.start(null, Editors::lost);
                } else session = EditorSession.start(new Editors.LiveWriter() {
                    private AccessibilityInputConnection current() {
                        // The framework returns a fresh connection wrapper for each request.
                        return getCurrentInputStarted() && Editors.writable(DirectInput.this, info, getCurrentInputEditorInfo())
                                ? getCurrentInputConnection() : null;
                    }
                    @Override public boolean submit(String text) {
                        AccessibilityInputConnection input = current();
                        if (input == null) return false;
                        input.commitText(text, 1, null);
                        return true;
                    }
                    @Override public boolean select(int start, int end) {
                        AccessibilityInputConnection input = current();
                        if (input == null) return false;
                        input.setSelection(start, end);
                        return true;
                    }
                }, Editors::lost, info.initialSelStart, info.initialSelEnd, false);
                DictationService.editorChanged();
            }

            @Override public void onUpdateSelection(int oldStart, int oldEnd, int start, int end, int cs, int ce) {
                super.onUpdateSelection(oldStart, oldEnd, start, end, cs, ce);
                if (session != null) session.selection(oldStart, oldEnd, start, end, cs, ce);
            }

            @Override public void onFinishInput() {
                leave();
                super.onFinishInput();
            }
        };
    }

    private void leave() {
        if (session != null) session.finish();
        session = null;
        DictationService.editorChanged();
    }
    @Override public boolean onUnbind(Intent intent) {
        leave(); connected = false;
        DictationService.update();
        return super.onUnbind(intent);
    }
    @Override public void onDestroy() {
        leave(); connected = false;
        DictationService.update();
        super.onDestroy();
    }
    @Override public void onAccessibilityEvent(AccessibilityEvent event) {}
    @Override public void onInterrupt() { leave(); }
}
