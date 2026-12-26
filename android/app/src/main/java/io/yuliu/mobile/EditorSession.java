package io.yuliu.mobile;

final class EditorSession {
    interface Writer { boolean submit(String text); }
    private static EditorSession focused;
    private final Writer writer;
    private final Runnable interrupted;
    private boolean armed;

    private EditorSession(Writer writer, Runnable interrupted) {
        this.writer = writer;
        this.interrupted = interrupted;
    }

    static EditorSession start(Writer writer, Runnable interrupted) {
        EditorSession previous = focused;
        focused = writer == null ? null : new EditorSession(writer, interrupted);
        if (previous != null && previous.armed) previous.abort();
        return focused;
    }

    void finish() {
        if (focused == this) {
            focused = null;
            if (armed) abort();
        }
    }

    private void abort() {
        armed = false;
        interrupted.run();
    }

    static EditorSession begin() {
        if (focused == null || focused.armed) return null;
        focused.armed = true;
        return focused;
    }

    boolean send(String result) {
        if (!armed || this != focused) return false;
        armed = false;
        return !result.isEmpty() && writer.submit(result);
    }

    void cancel() { armed = false; }
}
