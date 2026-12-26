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
                session = EditorSession.start(Editors.allowed(info) ? text -> {
                    AccessibilityInputConnection input = getCurrentInputConnection();
                    if (input == null || !getCurrentInputStarted()
                            || !Editors.allowed(getCurrentInputEditorInfo())) return false;
                    input.commitText(text, 1, null);
                    return true;
                } : null, Editors::lost);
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
