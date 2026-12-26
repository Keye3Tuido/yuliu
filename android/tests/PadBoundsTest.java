package io.yuliu.mobile;

/** Host test, no display or Android runtime required. */
public final class PadBoundsTest {
    private static void expect(PadBounds pad, int x, int y) {
        if (pad.x() != x || pad.y() != y) throw new AssertionError(pad.x() + "," + pad.y() + " != " + x + "," + y);
    }

    private static void portrait(PadBounds pad, int ime, boolean visible, boolean editor) {
        pad.fit(400, 800, 56, 8, 0, 24, 0, 40, ime, visible, editor);
    }

    public static void main(String[] args) {
        PadBounds pad = new PadBounds();
        portrait(pad, 0, false, false);
        pad.drag(-100, -100); expect(pad, 8, 32);
        pad.drag(999, 999); expect(pad, 336, 696);
        portrait(pad, 312, true, true); expect(pad, 336, 424);
        portrait(pad, 400, true, true); expect(pad, 336, 336);
        portrait(pad, 0, false, true); expect(pad, 336, 696); // hidden, still focused
        portrait(pad, 0, false, false); expect(pad, 336, 696);
        portrait(pad, 88, true, true); expect(pad, 336, 648); // compact voice keyboard
        portrait(pad, 0, false, false); expect(pad, 336, 696);
        portrait(pad, 0, false, true); expect(pad, 336, 376); // no IME signal
        portrait(pad, 0, false, false); expect(pad, 336, 696);
        portrait(pad, 0, true, false); expect(pad, 336, 376); // no height
        pad.fit(800, 400, 56, 8, 32, 24, 48, 0, 0, false, true);
        expect(pad, 688, 104);
        pad.fit(800, 400, 56, 8, 32, 24, 48, 0, 260, true, true);
        expect(pad, 688, 76);
        portrait(pad, 0, false, false); expect(pad, 336, 696); // rotate back
        pad.drag(182, 521);
        portrait(pad, 375, true, true); expect(pad, 182, 361);
        pad.drag(144, 217);
        portrait(pad, 0, false, false); expect(pad, 144, 217);
        pad.fit(48, 52, 56, 8, 32, 40, 32, 40, 52, true, true);
        expect(pad, 0, 0);
        System.out.println("PASS: pad bounds, measured IME, fallback, rotation, drag and restore");
    }
}
