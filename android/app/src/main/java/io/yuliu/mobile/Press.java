package io.yuliu.mobile;

/** Pure input state, always invoked on the UI thread. */
final class Press {
    static final long HOLD_MS = 330;
    enum Action { NONE, START, STOP, CANCEL }
    private boolean recording, down;
    private long origin;

    boolean recording() { return recording; }

    Action press(long t) {
        if (recording) return end(false);
        recording = down = true;
        origin = t;
        return Action.START;
    }

    Action release(long t) {
        if (!down) return Action.NONE;
        down = false;
        return t - origin >= HOLD_MS ? end(false) : Action.NONE;
    }

    Action end(boolean discard) {
        if (!recording) return Action.NONE;
        recording = down = false;
        return discard ? Action.CANCEL : Action.STOP;
    }
}
