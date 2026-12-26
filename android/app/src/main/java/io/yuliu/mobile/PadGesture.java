package io.yuliu.mobile;

/** One pointer sequence on the UI thread. Only a confirmed hold owns a recording. */
final class PadGesture {
    enum Action { NONE, HOLD, DRAG, CLICK, RELEASE, CANCEL }
    private enum State { IDLE, PENDING, DRAGGING, HOLDING }

    private final int slop;
    private State state = State.IDLE;
    private long origin, generation;
    private boolean alreadyListening;

    PadGesture(int slop) { this.slop = slop; }

    boolean active() { return state != State.IDLE; }
    boolean holding() { return state == State.HOLDING; }

    // Capture the returned token in the delayed callback, even for identical event timestamps.
    long down(long downTime, boolean listening) {
        origin = downTime;
        alreadyListening = listening;
        state = State.PENDING;
        return ++generation;
    }

    Action hold(long token, long now, boolean listening) {
        if (state != State.PENDING || token != generation || alreadyListening
                || now - origin < Press.HOLD_MS) return Action.NONE;
        if (listening) return cancel();
        state = State.HOLDING;
        return Action.HOLD;
    }

    Action move(long downTime, float dx, float dy) {
        if (downTime != origin) return Action.NONE;
        if (state == State.PENDING && Math.hypot(dx, dy) > slop) state = State.DRAGGING;
        return state == State.DRAGGING ? Action.DRAG : Action.NONE;
    }

    Action up(long downTime, long eventTime, float dx, float dy, boolean listening) {
        if (!active() || downTime != origin) return Action.NONE;
        if (eventTime < origin) return cancel();
        // UP may be the first delivered event outside the slop radius.
        Action motion = move(downTime, dx, dy);
        State ended = state;
        state = State.IDLE;
        if (motion == Action.DRAG) return Action.DRAG;
        long elapsed = eventTime - origin;
        if (ended == State.HOLDING) {
            if (!listening) return Action.NONE; // Timed out or failed to start.
            // A queued UP can predate the timer. Press.release would latch a short tap.
            return elapsed >= Press.HOLD_MS ? Action.RELEASE : Action.CANCEL;
        }
        // A delayed timer must not turn an unstarted hold into a latched recording.
        if (alreadyListening != listening || elapsed >= Press.HOLD_MS) return Action.NONE;
        return Action.CLICK;
    }

    Action cancel() {
        boolean owned = holding();
        state = State.IDLE;
        return owned ? Action.CANCEL : Action.NONE;
    }
}
