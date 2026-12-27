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

        Field(boolean ime, boolean report, int initialStart, int initialEnd) {
            if (initialStart != initialEnd) value.replace(1, 1, "测试"); // keep trailing 乙 sentinel
            start = lastStart = initialStart;
            end = lastEnd = initialEnd;
            session = EditorSession.start(this, () -> interruptions++, start, end, ime);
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
            assert left >= 1 && left < right && right == value.length() - 1;
            assert !Character.isLowSurrogate(value.charAt(left));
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

    private static void streamingSuffix() {
        String prefix = "第一段整理完成。".repeat(80);
        Field f = new Field(false, false);
        assert f.session.preview(prefix + "😀旧句");
        f.report();
        assert f.session.preview(prefix + "😁新句");
        assert f.start == 1 + prefix.length() && f.end == f.start + 4;
        assert f.session.preview(prefix + "😁新句续写");
        f.report();
        f.report();
        assert f.value.toString().equals("甲" + prefix + "😁新句续写乙");
        assert f.session.preview(prefix + "😁新句修订");
        assert f.start == 1 + prefix.length() + 4;
        assert f.session.send(prefix + "😁终稿"); // Revises an earlier word while selection is pending.
        f.report();
        assert f.start == 1 + prefix.length() + 2 && f.commits == 2;
        f.report();
        assert f.value.toString().equals("甲" + prefix + "😁终稿乙") && f.commits == 3;
        f.report();
        assert !f.session.preview("迟到");

        f = new Field(false, true);
        assert f.session.preview("保留前文草稿");
        f.report();
        assert f.session.send("保留前文");
        assert f.start == 5;
        f.report();
        assert f.value.toString().equals("甲保留前文乙");

        f = new Field(false, true);
        assert f.session.preview("保留原文");
        f.report();
        assert f.session.preview("保留改写");
        assert f.session.send("保留原文"); // The final reverted while the suffix was being selected.
        f.report();
        assert f.start == f.end && f.value.toString().equals("甲保留原文乙");
        assert f.commits == 2 && f.selections == 1;

        f = new Field(false, true);
        assert f.session.preview("原文末句");
        f.report();
        assert f.session.preview("原文修正");
        f.start = 1; // Entire session selected instead of the requested suffix.
        f.report();
        assert f.interruptions == 1 && f.commits == 1 && !f.session.send("原文定稿");

        f = new Field(false, true);
        assert f.session.preview("原文末句");
        f.report();
        assert f.session.preview("原文修正");
        f.session.cancel();
        f.report();
        assert f.start == 1 && f.selections == 2 && f.commits == 1;
        f.report();
        assert f.value.toString().equals("甲乙");
    }

    private static void firstFocus() {
        // Android can deliver a valid initial caret but no onUpdateSelection until the first edit.
        Field first = new Field(false, false);
        assert first.session.preview("你") && first.value.toString().equals("甲你乙");
        assert first.session.preview("你好");
        assert first.commits == 1; // Do not append until the editor acknowledges the first write.
        first.report();
        assert first.value.toString().equals("甲你好乙");
        first.report();
        assert first.session.send("你好") && first.commits == 2;

        Field silent = new Field(false, false);
        assert silent.session.preview("一");
        assert silent.session.preview("一二");
        silent.deadline.run();
        assert silent.interruptions == 1 && silent.commits == 1;
        assert !silent.session.send("一二三");

        Field late = new Field(false, false);
        late.session.finish();
        EditorSession pending = EditorSession.start(late, () -> late.interruptions++, -1, -1, false);
        assert EditorSession.begin() == pending;
        assert !pending.preview("位置未知") && late.commits == 0;
        assert !pending.preview("在座") && late.commits == 0;
        pending.selection(-1, -1, 1, 1, -1, -1);
        assert late.value.toString().equals("甲在座乙");
        pending.selection(1, 1, 3, 3, -1, -1);
        assert pending.preview("在做");
        assert late.start == 2 && late.end == 3;
        pending.selection(3, 3, 2, 3, -1, -1);
        pending.selection(2, 3, 3, 3, -1, -1);
        assert pending.send("在做") && late.commits == 2;
        assert late.value.toString().equals("甲在做乙");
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
        for (boolean ime : new boolean[]{false, true}) {
            // Unknown caret and foreign composition still fail closed; an ordinary
            // initial selection is covered by selectionStreams() below.
            for (int[] positions : new int[][]{{-1,-1,-1,-1}, {2,2,1,2}}) {
                int[] writes = {0};
                int a = positions[0], b = positions[1];
                EditorSession s = EditorSession.start(text -> { writes[0]++; return true; }, () -> {}, a, b, ime);
                s.selection(a,b,a,b,positions[2],positions[3]);
                assert EditorSession.hasEditor() && EditorSession.begin() == s;
                assert !s.preview("不替换选区") && writes[0] == 0;
                int[] failures = {0};
                assert !s.send("不覆盖", () -> failures[0]++) && writes[0] == 0;
                assert failures[0] == 1 && !s.send("重复");
            }
        }
    }

    private static void delayedFinal() {
        for (boolean ime : new boolean[]{false,true}) {
            Field f = new Field(ime, false);
            int[] failures = {0};
            assert f.session.preview("草稿");
            assert f.session.send("修订", () -> failures[0]++);
            f.deadline.run();
            f.report();
            assert failures[0] == 1 && f.value.toString().equals("甲草稿乙");

            f = new Field(ime, false);
            assert f.session.preview("草稿");
            assert f.session.send("排队终稿", () -> failures[0]++);
            EditorSession.discardPending();
            f.report();
            assert !f.session.send("迟到终稿") && failures[0] == 1;
            assert f.value.toString().equals("甲草稿乙");

            f = new Field(ime, false);
            assert f.session.preview("草稿");
            f.session.cancel();
            f.start = 0; f.end = 2;
            f.report();
            assert f.value.toString().equals("甲草稿乙");

            f = new Field(ime, false);
            assert f.session.preview("草稿");
            assert f.session.send("终稿", () -> failures[0]++);
            f.session.finish();
            f.report();
            assert failures[0] == 1 && f.value.toString().equals("甲草稿乙");
        }
        int[] writes = {0};
        EditorSession s = EditorSession.start(v -> { writes[0]++; return true; }, () -> {}, 0, 0, false);
        assert EditorSession.begin().send("一");
        assert !EditorSession.begin().send("无回执") && writes[0] == 1;
        s.selection(0,0,1,1,-1,-1);
        assert EditorSession.begin().send("二") && writes[0] == 2;
    }

    private static void followWritableTargets() {
        for (boolean ime : new boolean[]{true, false}) {
            Field field = new Field(ime, true);
            field.session.finish();
            EditorSession.Stream stream = new EditorSession.Stream();
            Runnable move = () -> { stream.detach(); stream.attach(); };
            EditorSession first = EditorSession.start(field, move, 1, 1, ime);
            assert stream.attach();
            stream.preview("前");
            first.selection(1,1,2,2,field.cs,field.ce);
            field.cs = field.ce = -1;
            field.start = field.end = 1;
            first.selection(2,2,1,1,-1,-1);
            stream.preview("前新");
            assert field.value.toString().equals("甲新前乙");
            first.selection(1,1,2,2,field.cs,field.ce);
            first.finish();
            stream.preview("前新过渡");
            StringBuilder other = new StringBuilder();
            EditorSession second = EditorSession.start(s -> { other.append(s); return true; }, move, 0, 0, false);
            assert stream.attach();
            first.selection(2,2,1,1,-1,-1);
            stream.preview("改写过去");
            assert other.length() == 0;
            assert stream.send("改写过去续写", null);
            assert other.toString().equals("续写");
            second.finish();
            stream.detach(); // The previous send completed the second session.
            StringBuilder pending = new StringBuilder();
            EditorSession third = EditorSession.start(s -> { pending.append(s); return true; }, move, 0, 0, false);
            assert stream.attach();
            stream.preview("改写过去续写新段");
            stream.preview("重写前缀");
            stream.preview("重写前缀未确认");
            assert pending.toString().equals("新段");
            third.selection(0,0,2,2,-1,-1);
            assert stream.send("重写前缀未确认现在", null);
            assert pending.toString().equals("新段现在");
            third.finish();
        }
    }


    private static void selectionStreams() {
        for (boolean ime : new boolean[]{false, true}) {
            Field f = new Field(ime, false, 1, 3); // "测试" is selected in "甲测试乙"
            assert f.session.preview("你好");
            f.report();
            assert f.value.toString().equals("甲你好乙");
            assert f.session.preview("你好啊");
            f.report();
            assert f.value.toString().equals("甲你好啊乙");
            assert f.session.send("你好啊！");
            f.report();
            assert f.value.toString().equals("甲你好啊！乙");
        }
    }

    public static void main(String[] args) {
        StringBuilder field = new StringBuilder("甲乙");
        int[] cancel = {0};
        assert EditorSession.begin() == null;
        EditorSession original = EditorSession.start(s -> { field.insert(1, s); return true; }, () -> cancel[0]++, 1, 1, false);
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
        EditorSession.start(text -> false, () -> {}, 0, 0, false);
        assert !EditorSession.begin().send("拒收");
        EditorSession.start(null, () -> {});
        assert EditorSession.begin() == null;
        assert Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        assert Editors.accepts(InputType.TYPE_NULL); // focused editor, no input-type whitelist
        assert !Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        assert !Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD);
        assert !Editors.accepts(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD);
        assert !Editors.accepts(InputType.TYPE_CLASS_NUMBER | InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        followWritableTargets();
        imePreview();
        firstFocus();
        directPreview();
        streamingSuffix();
        ownershipLost();
        finalOnly();
        delayedFinal();
        selectionStreams();
        System.out.println("PASS: IME composing, direct revisions, final translation, withdrawal and stale selection guards");
        System.out.println("PASS: direct insert, at most once, empty, cancel, focus switch, late finish, rejection and passwords");
    }
}
