package io.yuliu.mobile;

/** Main-thread, metadata-only ownership of one dictation range. Offsets are UTF-16 units. */
final class EditorSession {
    interface Writer {
        boolean submit(String text);
        default boolean finishOtherComposition() { return true; }
        default boolean compose(String text) { return false; }
        default boolean select(int start, int end) { return false; }
        default void after(long millis, Runnable timeout) {}
    }

    private enum Wait { NONE, CARET, RANGE }
    private static final long ACK_MS = 600;
    private static EditorSession focused;
    private final Writer writer;
    private final Runnable interrupted;
    private final boolean ime;
    private int start, end, compStart = -1, compEnd = -1, anchor;
    private boolean reported, armed, ending, live;
    private String shown = "", queued;
    private Wait waiting = Wait.NONE;
    private long deadline, request;

    private EditorSession(Writer writer, Runnable interrupted, int start, int end, boolean ime) {
        this.writer = writer;
        this.interrupted = interrupted;
        this.start = start;
        this.end = end;
        this.ime = ime;
    }

    static EditorSession start(Writer writer, Runnable interrupted) {
        return start(writer, interrupted, -1, -1, false);
    }

    static EditorSession start(Writer writer, Runnable interrupted, int start, int end, boolean ime) {
        EditorSession previous = focused;
        focused = writer == null ? null : new EditorSession(writer, interrupted, start, end, ime);
        if (previous != null) previous.abort();
        return focused;
    }

    static boolean hasEditor() { return focused != null; }

    void finish() {
        if (focused != this) return;
        focused = null;
        abort();
    }

    private void release() {
        armed = ending = false;
        waiting = Wait.NONE;
        queued = null;
        shown = "";
    }

    private void abort() {
        boolean notify = armed && !ending;
        release();
        if (notify) interrupted.run();
    }

    static EditorSession begin() {
        EditorSession s = focused;
        if (s == null || s.armed) return null;
        s.armed = true;
        s.anchor = s.start;
        // A direct connection cannot report command failures. Require evidence that
        // this editor actually sends selection notifications before committing a draft.
        s.live = (s.ime || s.reported) && s.start >= 0 && s.start == s.end
                && s.compStart == -1 && s.compEnd == -1;
        return s;
    }

    boolean preview(String text) {
        return live && request(text, false);
    }

    boolean send(String result) {
        if (result.isEmpty()) { cancel(); return false; }
        return request(result, true);
    }

    void cancel() { request("", true); }

    private boolean request(String text, boolean terminal) {
        if (!armed || ending || this != focused || expired()) return false;
        ending = terminal;
        if (waiting != Wait.NONE) {
            queued = text; // Coalesce full snapshots, including a final revision or cancellation.
            return true;
        }
        return apply(text);
    }

    private boolean apply(String text) {
        if (!live) return text.isEmpty() ? done() : commit(text);
        if (text.length() > Integer.MAX_VALUE - anchor) return fail();
        if (shown.equals(text) && (!ime || !ending || shown.isEmpty())) {
            return !ending || done();
        }
        if (ime) {
            if (ending) return commit(text);
            // Android suppresses callbacks when the composing range and caret do not move.
            boolean first = shown.isEmpty();
            boolean moved = text.length() != shown.length();
            shown = text;
            if (moved) expect(Wait.CARET);
            try {
                if (writer.compose(text)) return true;
                // An explicit rejection before any visible draft permits final-only input.
                if (!first || waiting != Wait.CARET) return fail();
                waiting = Wait.NONE;
                shown = "";
                live = false;
                return false;
            } catch (RuntimeException unavailable) { return fail(); }
        }
        if (!text.startsWith(shown)) {
            // Do not commit until the editor acknowledges exactly the range we own.
            queued = text;
            expect(Wait.RANGE);
            try {
                return writer.select(anchor, anchor + shown.length()) || fail();
            } catch (RuntimeException unavailable) { return fail(); }
        }
        return direct(text, text.substring(shown.length()));
    }

    private boolean direct(String snapshot, String insertion) {
        if (ending) return commit(insertion);
        shown = snapshot;
        expect(Wait.CARET);
        try {
            return writer.submit(insertion) || fail();
        } catch (RuntimeException unavailable) { return fail(); }
    }

    private boolean done() { release(); return true; }

    private boolean commit(String text) {
        release();
        // Never reuse the old position for a second preview before the commit is reported.
        start = end = -1;
        reported = false;
        try {
            if (!live && (compStart != -1 || compEnd != -1) && !writer.finishOtherComposition()) return false;
            return writer.submit(text);
        } catch (RuntimeException unavailable) { return false; }
    }

    private boolean fail() {
        start = end = -1;
        reported = false;
        abort();
        return false;
    }

    private void expect(Wait next) {
        waiting = next;
        long id = ++request;
        deadline = System.nanoTime() + ACK_MS * 1_000_000L;
        writer.after(ACK_MS, () -> {
            if (id == request && waiting != Wait.NONE) fail();
        });
    }

    private boolean expired() {
        if (waiting == Wait.NONE || System.nanoTime() - deadline < 0) return false;
        fail();
        return true;
    }

    void selection(int oldStart, int oldEnd, int nextStart, int nextEnd, int composingStart, int composingEnd) {
        if (focused != this || expired()) return;
        if (armed) {
            if (start == nextStart && end == nextEnd && compStart == composingStart && compEnd == composingEnd) return;
            // Some accessibility IME implementations pass oldSelEnd for both old offsets.
            boolean previous = oldEnd == end && (oldStart == start || (!ime && oldStart == end));
            int limit = anchor + shown.length();
            boolean composing = ime && !shown.isEmpty();
            if (waiting == Wait.NONE || !previous || nextEnd != limit
                    || nextStart != (waiting == Wait.RANGE ? anchor : limit)
                    || composingStart != (composing ? anchor : -1) || composingEnd != (composing ? limit : -1)) {
                fail(); // Includes manual motion, foreign composition, filters and reordered callbacks.
                return;
            }
        }
        start = nextStart; end = nextEnd;
        compStart = composingStart; compEnd = composingEnd;
        reported = true;
        Wait ack = waiting;
        waiting = Wait.NONE;
        String latest = queued;
        queued = null;
        if (ack == Wait.RANGE) direct(latest, latest);
        else if (latest != null) apply(latest);
    }
}
