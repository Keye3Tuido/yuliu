package io.yuliu.mobile;

import android.text.InputType;

public final class InputTest {
    public static void main(String[] args) {
        StringBuilder field = new StringBuilder("甲乙");
        int[] cancel = {0};
        assert EditorSession.begin() == null;
        EditorSession original = EditorSession.start(s -> { field.insert(1, s); return true; }, () -> cancel[0]++);
        EditorSession speech = EditorSession.begin();
        assert speech == original && EditorSession.begin() == null;
        assert speech.send("你好，Android！");
        assert !speech.send("重复");
        assert field.toString().equals("甲你好，Android！乙");
        EditorSession.begin().cancel();
        assert !original.send("取消");
        assert !EditorSession.begin().send("");
        EditorSession old = EditorSession.begin();
        EditorSession other = EditorSession.start(text -> { throw new AssertionError("wrong input"); }, () -> cancel[0]++);
        assert !old.send("失焦") && cancel[0] == 1;
        original.finish(); // A delayed callback must not destroy the new editor.
        assert EditorSession.begin() == other;
        other.finish();
        assert cancel[0] == 2 && !other.send("回焦") && EditorSession.begin() == null;
        assert field.toString().equals("甲你好，Android！乙");
        EditorSession.start(text -> false, () -> {});
        assert !EditorSession.begin().send("拒收");
        EditorSession.start(null, () -> {});
        assert EditorSession.begin() == null;
        assert Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        assert !Editors.accepts(InputType.TYPE_NULL);
        assert !Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        assert !Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        assert !Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD);
        assert !Editors.accepts(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        System.out.println("PASS: direct insert, at most once, empty, cancel, focus switch, late finish, rejection and passwords");
    }
}
