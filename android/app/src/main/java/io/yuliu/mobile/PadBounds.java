package io.yuliu.mobile;

/** Screen-coordinate limits. Only an intentional drag changes the preferred position. */
final class PadBounds {
    private float preferredX = 1f, preferredY = 1f / 3f;
    private int left, top, right, bottom, visibleBottom;
    private boolean measuredIme;

    void fit(int width, int height, int size, int gap, int insetLeft, int insetTop,
             int insetRight, int insetBottom, int keyboardBottomInset, boolean imeVisible, boolean editor) {
        int maxX = Math.max(0, width - size), maxY = Math.max(0, height - size);
        left = Math.min(maxX, insetLeft + gap);
        top = Math.min(maxY, insetTop + gap);
        right = Math.max(left, maxX - insetRight - gap);
        bottom = Math.max(top, maxY - insetBottom - gap);

        // Some overlays get no IME insets at all. Use the upper screen while an editor
        // is active, but trust a measured keyboard disappearing even if focus stays.
        if (!editor) measuredIme = false;
        int limit = height - keyboardBottomInset;
        if (keyboardBottomInset > insetBottom) {
            if (editor) measuredIme = true;
        } else if (imeVisible || (editor && !measuredIme)) {
            limit = Math.round(height * (height > width ? 0.55f : 0.42f));
        }
        visibleBottom = clamp(limit - size - gap, top, bottom);
    }

    void drag(int x, int y) {
        if (right > left) preferredX = (float)(clamp(x, left, right) - left) / (right - left);
        if (bottom > top) preferredY = (float)(clamp(y, top, visibleBottom) - top) / (bottom - top);
    }

    int x() { return left + Math.round(preferredX * (right - left)); }
    int y() { return Math.min(visibleBottom, top + Math.round(preferredY * (bottom - top))); }

    private static int clamp(int value, int min, int max) {
        return Math.max(min, Math.min(value, max));
    }
}
