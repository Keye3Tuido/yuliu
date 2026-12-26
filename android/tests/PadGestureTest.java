package io.yuliu.mobile;

public final class PadGestureTest {
    private static final long T = 1000, LIMIT = T + Press.HOLD_MS;
    private static final PadGesture.Action NONE = PadGesture.Action.NONE;

    private static void expect(PadGesture.Action actual, PadGesture.Action wanted) {
        if (actual != wanted) throw new AssertionError(actual + " != " + wanted);
    }

    private static void require(boolean condition) {
        if (!condition) throw new AssertionError();
    }

    private static void tapsAndDrag() {
        PadGesture g = new PadGesture(5);
        require(!g.active());
        long token = g.down(T, false);
        require(g.active() && !g.holding());
        expect(g.move(T, 3, 4), NONE); // Exactly at slop.
        expect(g.hold(token, LIMIT - 1, false), NONE);
        expect(g.up(T, LIMIT - 1, 3, 4, false), PadGesture.Action.CLICK);
        expect(g.up(T, LIMIT, 0, 0, false), NONE);
        expect(g.hold(token, LIMIT, false), NONE);

        for (boolean listening : new boolean[] {false, true}) {
            token = g.down(T, listening);
            expect(g.move(T, -3, 4.01f), PadGesture.Action.DRAG);
            expect(g.hold(token, LIMIT, listening), NONE);
            expect(g.move(T, 0, 0), PadGesture.Action.DRAG);
            expect(g.up(T, LIMIT + 10, 0, 0, listening), PadGesture.Action.DRAG);
            require(!g.active());
            g.down(T, listening);
            expect(g.up(T, T + 20, -6, 0, listening), PadGesture.Action.DRAG);
        }
        token = g.down(T, true);
        expect(g.hold(token, LIMIT, true), NONE);
        expect(g.move(T, 6, 0), PadGesture.Action.DRAG);
        expect(g.cancel(), NONE); // Never cancel a previous tap recording.
        g.down(T, true);
        expect(g.up(T, T + 50, 0, 0, true), PadGesture.Action.CLICK);
    }

    private static void holds() {
        PadGesture g = new PadGesture(5);
        Press press = new Press();
        long token = g.down(T, false);
        expect(g.hold(token, LIMIT, false), PadGesture.Action.HOLD);
        require(g.holding() && press.press(T) == Press.Action.START);
        expect(g.hold(token, LIMIT + 1, true), NONE);
        expect(g.move(T, 400, -900), NONE);
        require(g.holding() && press.recording());
        expect(g.up(T, LIMIT, -999, 200, true), PadGesture.Action.RELEASE);
        require(press.release(LIMIT) == Press.Action.STOP && !g.active());
        expect(g.cancel(), NONE);
        expect(g.up(T, LIMIT + 1, 0, 0, true), NONE);

        token = g.down(T, false);
        expect(g.hold(token, LIMIT + 60, false), PadGesture.Action.HOLD);
        expect(g.cancel(), PadGesture.Action.CANCEL); // Multi-pointer / system cancel.
        expect(g.cancel(), NONE);
        expect(g.up(T, LIMIT + 150, 0, 0, true), NONE);

        token = g.down(T, false);
        expect(g.hold(token, LIMIT, false), PadGesture.Action.HOLD);
        expect(g.up(T, LIMIT - 1, 0, 0, true), PadGesture.Action.CANCEL);
        token = g.down(T, false);
        expect(g.hold(token, LIMIT, false), PadGesture.Action.HOLD);
        require(press.press(T) == Press.Action.START);
        require(press.end(false) == Press.Action.STOP); // Service timeout.
        expect(g.up(T, LIMIT + 90000, 0, 0, press.recording()), NONE);
        require(!press.recording() && !g.active());
    }

    private static void staleAndInterrupted() {
        PadGesture g = new PadGesture(5);
        long stale = g.down(T, false);
        expect(g.cancel(), NONE);
        expect(g.hold(stale, LIMIT, false), NONE);
        long token = g.down(T, false);
        expect(g.hold(stale, LIMIT, false), NONE); // Even when downTime is reused.
        expect(g.move(T - 1, 50, 0), NONE);
        expect(g.up(T - 1, T + 20, 0, 0, false), NONE);
        require(g.active());
        expect(g.up(T, LIMIT, 0, 0, false), NONE); // Timer too late.
        expect(g.hold(token, LIMIT + 1, false), NONE);
        g.down(T, true);
        expect(g.up(T, T + 40, 0, 0, false), NONE); // Tap recording already stopped.
        token = g.down(T, false);
        expect(g.hold(token, LIMIT, true), NONE); // Another input started.
        expect(g.hold(token, LIMIT + 20, false), NONE);
        require(!g.active());
        g.down(T, false);
        expect(g.up(T, T - 1, 0, 0, false), NONE);
        require(!g.active());
    }

    public static void main(String[] args) {
        tapsAndDrag();
        holds();
        staleAndInterrupted();
        System.out.println("PASS: pad taps, hold lock, drag, stale callbacks, cancel and timeout");
    }
}
