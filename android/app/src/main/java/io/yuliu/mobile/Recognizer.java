package io.yuliu.mobile;

import android.content.res.AssetManager;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.*;

/** One model on the engine executor. No audio or transcriptions on disk. */
final class Recognizer implements AutoCloseable {
    private long handle;
    private static native long create(String dir);
    private static native byte[] feed(long handle, short[] pcm, int count, boolean finish);
    private static native void clear(long handle, boolean destroy);

    Recognizer(AssetManager assets, File dir) throws IOException, GeneralSecurityException {
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("无法创建模型目录");
        byte[] buffer = new byte[131072];
        try (BufferedReader reader = new BufferedReader(new InputStreamReader(
                assets.open("model.sha256"), StandardCharsets.UTF_8))) {
            for (String row; (row = reader.readLine()) != null; ) {
                String[] info = row.split(" ");
                if (info.length != 2 || !info[1].matches("[a-z0-9_.]+") || info[1].startsWith("."))
                    throw new IOException("模型清单无效");
                File to = new File(dir, info[1]);
                if (to.isFile() && valid(to, info[0], buffer)) continue;
                File tmp = new File(dir, info[1] + ".part");
                try {
                    try (InputStream in = assets.open(info[1]); OutputStream out = new FileOutputStream(tmp)) {
                        for (int n; (n = in.read(buffer)) != -1; ) out.write(buffer, 0, n);
                    }
                    if (!valid(tmp, info[0], buffer) || !tmp.renameTo(to))
                        throw new IOException("模型校验失败，请确认空间足够");
                } finally { if (tmp.exists()) tmp.delete(); }
            }
        }
        start(dir);
    }

    Recognizer(File dir) throws IOException { start(dir); }

    private void start(File dir) throws IOException {
        System.loadLibrary("recognizer");
        handle = create(dir.getAbsolutePath());
        if (handle == 0) throw new IOException("无法启动离线识别");
    }

    static boolean valid(File path, String expected, byte[] buffer) throws IOException, GeneralSecurityException {
        MessageDigest sum = MessageDigest.getInstance("SHA-256");
        try (FileInputStream in = new FileInputStream(path)) {
            for (int n; (n = in.read(buffer)) != -1; ) sum.update(buffer, 0, n);
        }
        return new java.math.BigInteger(1, sum.digest()).equals(new java.math.BigInteger(expected, 16));
    }

    String accept(short[] pcm, int count, boolean last) {
        if (handle == 0) throw new IllegalStateException("识别引擎已关闭");
        return new String(feed(handle, pcm, count, last), StandardCharsets.UTF_8).trim();
    }

    void reset() { clear(handle, false); }
    public void close() { clear(handle, true); handle = 0; }
}
