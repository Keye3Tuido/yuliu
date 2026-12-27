package io.yuliu.mobile;

/** Main-thread, metadata-only ownership of one dictation range. Offsets are UTF-16 units. */
final class EditorSession {
    interface Writer {
        boolean submit(String text);
        default boolean allowCaption() { return false; }
        default void finishComposition() {}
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
    private int requestedStart;
    private boolean armed, ending, live, awaitingInitial;
    private Runnable finalFailure;
    private String shown = "", queued;
    private Wait waiting = Wait.NONE;
    private long deadline, request;

    private EditorSession(Writer writer, Runnable interrupted, int start, int end, boolean ime) {
        this.writer = writer;
        this.interrupted = interrupted;
        this.start = start;
        this.end = end;
        this.ime = ime;
        awaitingInitial = start == -1 && end == -1;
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

    boolean mayShowCaption() {
        try { return focused == this && writer.allowCaption(); }
        catch (RuntimeException unavailable) { return false; }
    }

    /** One recording can have many independently owned insertion ranges. */
    static final class Stream {
        private EditorSession target;
        private String latest = "", prefix = "";

        boolean attach() {
            if (target == null) {
                prefix = latest;
                target = begin();
            }
            return target != null;
        }

        void detach() { target = null; }

        // Snapshots are cumulative. An old correction spanning the boundary
        // must not replay the old field or erase a confirmed new span.
        private String suffix(String snapshot) {
            latest = snapshot;
            if (!snapshot.startsWith(prefix)) {
                prefix = snapshot;
                if (target != null) {
                    // An outstanding setSelection may still move the caret.
                    if (target.waiting != Wait.NONE) target.start = target.end = -1;
                    target.freeze();
                    target = begin();
                }
                return "";
            }
            return snapshot.substring(prefix.length());
        }

        String preview(String snapshot) {
            String text = suffix(snapshot);
            EditorSession current = target;
            if (current == null || text.isEmpty() || current.preview(text)) return "";
            return current == target && current.mayShowCaption() ? text : "";
        }

        boolean send(String snapshot, Runnable failure) {
            String text = suffix(snapshot);
            if (target == null) return false;
            if (text.isEmpty()) { target.freeze(); return false; }
            return target.send(text, failure);
        }

        void cancel() { if (target != null) target.cancel(); }
    }

    private void freeze() {
        boolean finish = ime && live && !shown.isEmpty() && compStart == anchor
                && compEnd == anchor + shown.length();
        release();
        if (finish) {
            try { writer.finishComposition(); }
            catch (RuntimeException ignored) { /* wait for a safe selection */ }
        }
    }

    // Do not let a queued command survive a service stop and subsequent restart.
    static void discardPending() {
        if (focused != null && focused.armed) {
            focused.start = focused.end = -1;
            focused.release();
        }
    }

    void finish() {
        if (focused != this) return;
        focused = null;
        abort();
    }

    private void release() {
        armed = ending = awaitingInitial = false;
        finalFailure = null;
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
        // EditorInfo supplies the initial caret or selection start; some editors
        // only notify after a write. A live selection still receives normal
        // typing (the first write replaces it); never track or delete it.
        // Every subsequent direct edit still waits for a matching selection callback.
        s.live = s.start >= 0 && s.compStart == -1 && s.compEnd == -1;
        return s;
    }

    boolean preview(String text) {
        if (armed && !ending && awaitingInitial && focused == this) {
            // Keep only the latest hypothesis until the first caret arrives.
            queued = text;
            return false;
        }
        return live && request(text, false);
    }

    boolean send(String result) { return send(result, null); }

    boolean send(String result, Runnable failure) {
        if (result.isEmpty()) { cancel(); return false; }
        if (!armed || ending || this != focused) return false;
        finalFailure = failure;
        return request(result, true);
    }

    void cancel() { request("", true); }

    private boolean request(String text, boolean terminal) {
        if (!armed || ending || this != focused) return false;
        ending = terminal;
        if (expired()) return false;
        if (waiting != Wait.NONE) {
            queued = text; // Coalesce full snapshots, including a final revision or cancellation.
            return true;
        }
        return apply(text);
    }

    private boolean apply(String text) {
        if (!live) {
            if (text.isEmpty()) return done();
            // Only a rejected composing command with an unchanged, known caret
            // permits a final insert. Never replace a foreign composition; an
            // initial selection is replaced by the first ordinary write above.
            if (start < 0 || start != end || compStart != -1 || compEnd != -1) return fail();
            return commit(text);
        }
        if (text.length() > Integer.MAX_VALUE - anchor) return fail();
        if (start == end && shown.equals(text) && (!ime || !ending || shown.isEmpty())) {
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
        // A prior range acknowledgement may have arrived after the snapshot changed.
        // Reuse only the verified selection; if a revision reaches further back, reselect.
        int keep = start - anchor;
        if (!text.regionMatches(0, shown, 0, keep)) {
            int prefix = 0;
            while (prefix < keep && prefix < text.length()) {
                int cp = shown.codePointAt(prefix);
                if (cp != text.codePointAt(prefix)) break;
                prefix += Character.charCount(cp);
            }
            requestedStart = anchor + prefix;
            queued = text;
            expect(Wait.RANGE);
            try {
                return writer.select(requestedStart, anchor + shown.length()) || fail();
            } catch (RuntimeException unavailable) { return fail(); }
        }
        return direct(text, text.substring(keep));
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
        Runnable failure = finalFailure;
        release();
        // Do not infer the next caret from an unacknowledged command.
        start = end = -1;
        try {
            if (writer.submit(text)) return true;
        } catch (RuntimeException unavailable) { /* Never retry a possibly applied edit. */ }
        if (failure != null && focused == this) failure.run();
        return false;
    }

    private boolean fail() {
        Runnable failure = finalFailure;
        start = end = -1;
        abort();
        if (failure != null && focused == this) failure.run();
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
        // A missing initial position may arrive after recording starts but before any edit.
        if (armed && awaitingInitial && !ending && !live && start == -1 && end == -1
                && oldStart == -1 && oldEnd == -1 && nextStart >= 0 && nextStart == nextEnd
                && compStart == -1 && compEnd == -1 && composingStart == -1 && composingEnd == -1) {
            awaitingInitial = false;
            start = end = anchor = nextStart;
            live = true;
            String latest = queued;
            queued = null;
            if (latest != null) apply(latest);
            return;
        }
        if (armed) {
            if (start == nextStart && end == nextEnd && compStart == composingStart && compEnd == composingEnd) return;
            // Some accessibility IME implementations pass oldSelEnd for both old offsets.
            boolean previous = oldEnd == end && (oldStart == start || (!ime && oldStart == end));
            int limit = anchor + shown.length();
            boolean composing = ime && !shown.isEmpty();
            if (waiting == Wait.NONE || !previous || nextEnd != limit
                    || nextStart != (waiting == Wait.RANGE ? requestedStart : limit)
                    || composingStart != (composing ? anchor : -1) || composingEnd != (composing ? limit : -1)) {
                if (ending) { fail(); return; }
                start = nextStart; end = nextEnd;
                compStart = composingStart; compEnd = composingEnd;
                freeze();
                interrupted.run();
                return;
            }
        }
        awaitingInitial = false;
        start = nextStart; end = nextEnd;
        compStart = composingStart; compEnd = composingEnd;
        waiting = Wait.NONE;
        String latest = queued;
        queued = null;
        if (latest != null) apply(latest);
    }
}
