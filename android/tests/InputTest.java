package io.yuliu.mobile;

import android.text.InputType;

public final class InputTest {
    /** No editor reads: explicitly deliver selection notifications after each IPC step. */
    private static final class Field implements EditorSession.Writer {
        final StringBuilder value = new StringBuilder("甲乙");
        final EditorSession session;
        int start = 1, end = 1, cs = -1, ce = -1, lastStart = 1, lastEnd = 1;
        int commits, selections, compositions, interruptions;
        Runnable deadline;
        boolean rejectSelect;

        Field(boolean ime, boolean report) {
            session = EditorSession.start(this, () -> interruptions++, 1, 1, ime);
            if (report) report();
            assert EditorSession.begin() == session;
        }

        void report() {
            int oldStart = lastStart, oldEnd = lastEnd;
            lastStart = start; lastEnd = end;
            session.selection(oldStart, oldEnd, start, end, cs, ce);
        }

        @Override public void after(long ms, Runnable task) { deadline = task; }
        @Override public boolean select(int left, int right) {
            selections++;
            if (rejectSelect) return false;
            assert left == 1 && right == value.length() - 1;
            start = left; end = right;
            return true;
        }
        @Override public boolean submit(String text) {
            commits++;
            return replace(text, false);
        }
        @Override public boolean compose(String text) {
            compositions++;
            return replace(text, true);
        }
        private boolean replace(String text, boolean compose) {
            int from = cs < 0 ? start : cs;
            value.replace(from, ce < 0 ? end : ce, text);
            start = end = from + text.length();
            cs = compose && !text.isEmpty() ? from : -1;
            ce = cs < 0 ? -1 : end;
            assert value.charAt(0) == '甲' && value.charAt(value.length()-1) == '乙';
            return true;
        }
    }

    private static void imePreview() {
        Field f = new Field(true, false);
        assert f.session.preview("你");
        assert f.session.preview("你我");
        assert f.session.preview("你好😀");
        assert f.compositions == 1;
        Runnable stale = f.deadline;
        f.report(); // Only the latest queued snapshot is composed.
        stale.run();
        assert f.value.toString().equals("甲你好😀乙") && f.compositions == 2;
        f.report();
        assert f.session.preview("您好😀"); // Same UTF-16 length; Android may not notify.
        assert f.session.send("Hello!");
        assert !f.session.send("duplicate");
        f.session.cancel();
        assert f.value.toString().equals("甲Hello!乙") && f.commits == 1 && f.cs == -1;

        f = new Field(true, true);
        assert f.session.preview("撤回");
        f.report();
        f.session.cancel();
        assert f.value.toString().equals("甲乙") && f.commits == 1;

        f = new Field(true, true);
        assert f.session.preview("改");
        f.cs = f.ce = -1; // composing rejected, no proof that the next write replaces it
        f.report();
        assert f.interruptions == 1 && !f.session.send("不要追加");
        assert f.value.toString().equals("甲改乙");
    }

    private static void directPreview() {
        Field f = new Field(false, true);
        assert f.session.preview("你");
        f.report();
        assert f.session.preview("你好😀");
        f.report();
        assert f.selections == 0 && f.value.toString().equals("甲你好😀乙");
        assert f.session.preview("您好");
        assert f.selections == 1 && f.commits == 2;
        f.report(); // confirmed range, now replace it
        assert f.value.toString().equals("甲您好乙");
        f.lastStart = f.lastEnd; // AOSP accessibility reports oldSelEnd twice.
        f.report();
        assert f.session.send("Hello!");
        f.session.cancel(); // service finally clause must not withdraw a queued final
        assert EditorSession.begin() == null && !f.session.send("duplicate");
        assert f.commits == 3;
        f.report();
        assert f.commits == 4 && f.value.toString().equals("甲Hello!乙");
        f.report();
        assert !f.session.preview("late");

        f = new Field(false, true);
        assert f.session.preview("撤回");
        f.session.cancel();
        assert f.selections == 0 && EditorSession.begin() == null;
        f.report();
        assert f.selections == 1 && f.commits == 1;
        f.report();
        assert f.value.toString().equals("甲乙");

        f = new Field(false, true);
        assert f.session.preview("不重复");
        f.report();
        assert f.session.send("不重复") && f.commits == 1 && f.selections == 0;
    }

    private static void ownershipLost() {
        for (boolean ime : new boolean[]{false, true}) {
            Field f = new Field(ime, true);
            assert f.session.preview("原文");
            f.report();
            f.start = f.end = 0;
            f.report();
            assert f.interruptions == 1 && !f.session.send("不能写");
            f.session.cancel();
            assert f.value.toString().equals("甲原文乙");

            f = new Field(ime, true);
            assert f.session.preview("草稿");
            assert f.session.preview("排队");
            f.deadline.run();
            f.report();
            assert f.interruptions == 1 && !f.session.send("迟到");
            assert f.value.toString().equals("甲草稿乙");
        }
        Field f = new Field(false, true);
        assert f.session.preview("原文");
        f.report();
        assert f.session.send("最终");
        f.deadline.run();
        f.report(); // delayed setSelection confirmation after abandonment
        assert f.commits == 1;

        f = new Field(false, true);
        assert f.session.preview("原文");
        f.report();
        f.rejectSelect = true;
        assert !f.session.send("不追加");
        assert f.commits == 1;

        f = new Field(false, true);
        assert f.session.preview("原文");
        f.report();
        assert f.session.preview("修订");
        f.start = 0; // expanded selection is not ours
        f.report();
        assert f.interruptions == 1 && f.commits == 1;

        f = new Field(false, true);
        assert f.session.preview("原文");
        f.report();
        assert f.session.send("翻译");
        EditorSession.start(null, () -> {});
        f.report();
        assert f.commits == 1 && !EditorSession.hasEditor();
    }

    private static void finalOnly() {
        StringBuilder committed = new StringBuilder();
        EditorSession unsupported = EditorSession.start(text -> { committed.append(text); return true; },
                () -> { throw new AssertionError("first composition was rejected"); }, 0, 0, true);
        assert EditorSession.begin() == unsupported;
        assert !unsupported.preview("不支持临时输入");
        assert unsupported.send("只写一次") && committed.toString().equals("只写一次");
        Field noReports = new Field(false, false);
        assert !noReports.session.preview("不能尝试");
        assert noReports.session.send("一次") && noReports.commits == 1;
        for (boolean ime : new boolean[]{false, true}) {
            for (int[] positions : new int[][]{{-1,-1,-1,-1}, {1,3,-1,-1}, {2,2,1,2}}) {
                int[] writes = {0};
                int a = positions[0], b = positions[1];
                EditorSession s = EditorSession.start(text -> { writes[0]++; return true; }, () -> {}, a, b, ime);
                s.selection(a,b,a,b,positions[2],positions[3]);
                assert EditorSession.hasEditor() && EditorSession.begin() == s;
                assert !s.preview("不替换选区") && writes[0] == 0;
                assert s.send("一次") && writes[0] == 1;
            }
        }
    }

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
        imePreview();
        directPreview();
        ownershipLost();
        finalOnly();
        System.out.println("PASS: IME composing, direct revisions, final translation, withdrawal and stale selection guards");
        System.out.println("PASS: direct insert, at most once, empty, cancel, focus switch, late finish, rejection and passwords");
    }
}
