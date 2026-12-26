package io.yuliu.mobile;

import android.content.res.AssetManager;
import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

/** Offline second pass. The caller owns the utterance and the dedicated model directory. */
final class SenseVoice implements AutoCloseable {
    private long handle;
    private static native long create(String model, String tokens);
    private static native byte[] decode(long handle, short[] pcm, int count);
    private static native void destroy(long handle);

    SenseVoice(AssetManager assets, File dir) throws Exception {
        Recognizer.unpack(assets, dir, "sensevoice/", "model.int8.onnx", "tokens.txt");
        System.loadLibrary("recognizer");
        handle = create(new File(dir, "model.int8.onnx").getAbsolutePath(),
                        new File(dir, "tokens.txt").getAbsolutePath());
        if (handle == 0) throw new IOException("无法启动 SenseVoice 识别");
    }

    synchronized String recognize(short[] pcm, int count) {
        if (handle == 0) throw new IllegalStateException("识别引擎已关闭");
        if (pcm == null || count < 0 || count > pcm.length || count > 20 * 16000)
            throw new IllegalArgumentException("音频长度无效");
        if (count < 1600) return ""; // Less than 100 ms at 16 kHz.
        return new String(decode(handle, pcm, count), StandardCharsets.UTF_8).trim();
    }

    @Override public synchronized void close() {
        if (handle != 0) {
            destroy(handle);
            handle = 0;
        }
    }
}
