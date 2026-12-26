package io.yuliu.mobile;

public final class PressTest {
    static void check(Press.Action a, Press.Action b) { if (a!=b) throw new AssertionError(a+" != "+b); }
    public static void main(String[] ignored) {
        Press p=new Press();
        check(p.release(1),Press.Action.NONE);
        check(p.press(10),Press.Action.START);
        check(p.release(10+Press.HOLD_MS-1),Press.Action.NONE);
        if (!p.recording()) throw new AssertionError("first tap did not latch");
        check(p.press(950),Press.Action.STOP);
        check(p.release(951),Press.Action.NONE);
        check(p.press(1200),Press.Action.START);
        check(p.release(1200+Press.HOLD_MS),Press.Action.STOP);
        check(p.press(2400),Press.Action.START);
        check(p.end(true),Press.Action.CANCEL);
        check(p.release(2500),Press.Action.NONE);
        check(p.press(3000),Press.Action.START);
        check(p.end(false),Press.Action.STOP);
        check(p.release(4400),Press.Action.NONE);
        if (p.recording()) throw new AssertionError("still recording");
        System.out.println("PASS: tap / hold boundary / cancel / timeout / no duplicate release");
    }
}
