package io.yuliu.mobile;

import java.io.*;
import java.net.HttpURLConnection;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Set;
import java.util.concurrent.*;

/** One official file in a private stage. Only the caller can publish the verified file. */
final class ModelDownload {
    interface Listener { void update(long bytes, String phase); }
    private static final int BUFFER = 128 * 1024;
    private volatile boolean cancelled;

    // Never call disconnect on the UI thread: it can wait on a socket read.
    void cancel() { cancelled = true; }

    private void check() throws IOException {
        if (cancelled || Thread.currentThread().isInterrupted()) throw new InterruptedIOException("已取消");
    }

    void fetch(String[] urls, File target, long size, String sha256, Listener listener) throws IOException {
        check();
        if (size <= 0 || urls.length == 0 || !target.createNewFile()) throw new IOException("下载参数或文件无效");
        boolean verified = false;
        try {
            for (int i = 0; ; i++) {
                check();
                listener.update(0, i == 0 ? "正在连接" : "正在重试");
                String url = urls[i % urls.length];
                try {
                    try {
                        new Transfer(target, size, listener).run(url, size >= 3);
                    } catch (NoRange ignored) {
                        check();
                        listener.update(0, "正在重试");
                        new Transfer(target, size, listener).run(url, false);
                    }
                    check();
                    listener.update(size, "正在校验");
                    verify(target, size, sha256);
                    check();
                    verified = true;
                    return;
                } catch (IOException e) {
                    check();
                    if (i + 1 >= Math.max(2, urls.length)) throw e;
                }
            }
        } finally {
            if (!verified) target.delete();
        }
    }

    private static final class NoRange extends IOException {}

    private final class Transfer {
        final File target;
        final long size;
        final Listener listener;
        final Set<HttpURLConnection> active = ConcurrentHashMap.newKeySet();
        final ExecutorService pool = Executors.newFixedThreadPool(3, r -> new Thread(r, "model-download"));
        final CompletionService<Void> jobs = new ExecutorCompletionService<>(pool);
        volatile int parts = 1;
        long received;

        Transfer(File target, long size, Listener listener) {
            this.target = target; this.size = size; this.listener = listener;
        }

        void run(String url, boolean range) throws IOException {
            try {
                jobs.submit(() -> read(url, 0, range ? size / 3 : size, range));
                for (int done = 0; done < parts; ) {
                    check();
                    Future<Void> job = jobs.poll(100, TimeUnit.MILLISECONDS);
                    if (job != null) { job.get(); done++; }
                }
            } catch (ExecutionException e) {
                Throwable cause = e.getCause();
                if (cause instanceof IOException) throw (IOException)cause;
                throw new IOException("模型下载失败", cause);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                throw new InterruptedIOException("已取消");
            } finally {
                pool.shutdownNow();
                for (HttpURLConnection c : active) c.disconnect();
                // Close every writer before retrying, verifying or cleaning the stage.
                boolean interrupted = false;
                while (!pool.isTerminated()) {
                    try { pool.awaitTermination(1, TimeUnit.SECONDS); }
                    catch (InterruptedException e) { interrupted = true; }
                }
                if (interrupted) Thread.currentThread().interrupt();
            }
        }

        private void track(HttpURLConnection c) throws IOException {
            c.setConnectTimeout(8000);
            c.setReadTimeout(12000);
            active.add(c);
            check();
        }

        // Use the first real slice as the capability probe. A 200 body is already the full download.
        private Void read(String url, long start, long end, boolean range) throws IOException {
            check();
            String bounds = start + "-" + (end - 1);
            HttpURLConnection c = ModelNetwork.download(url, range ? "bytes=" + bounds : null, this::track);
            try {
                int status = c.getResponseCode();
                if (status == 200 && start == 0) {
                    if (c.getHeaderField("Content-Range") != null) throw new IOException("完整响应包含分段信息");
                    end = size;
                } else if (status != 206) {
                    throw new NoRange();
                } else if (!("bytes " + bounds + "/" + size).equals(c.getHeaderField("Content-Range"))) {
                    throw new IOException("模型分段范围错误");
                }
                long length = c.getContentLengthLong();
                if (length != -1 && length != end - start) throw new IOException("模型分段长度错误");
                if (status == 206 && start == 0) {
                    parts = 3;
                    long split = size / 3;
                    jobs.submit(() -> read(url, split, split * 2, true));
                    jobs.submit(() -> read(url, split * 2, size, true));
                }
                try (InputStream in = c.getInputStream(); RandomAccessFile file = new RandomAccessFile(target, "rw")) {
                    byte[] buffer = new byte[BUFFER];
                    file.seek(start);
                    for (long left = end - start; left > 0; ) {
                        check();
                        int n = in.read(buffer, 0, (int)Math.min(buffer.length, left));
                        if (n < 0) throw new EOFException("模型下载不完整");
                        check();
                        file.write(buffer, 0, n);
                        left -= n;
                        synchronized (this) { listener.update(received += n, "正在下载"); }
                    }
                    if (in.read() != -1) throw new IOException("模型数据超出预期大小");
                }
            } finally {
                c.disconnect();
                active.remove(c);
            }
            return null;
        }
    }

    private void verify(File file, long size, String expected) throws IOException {
        if (file.length() != size) throw new IOException("模型大小错误");
        MessageDigest digest;
        try { digest = MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException e) { throw new IOException(e); }
        byte[] buffer = new byte[BUFFER];
        try (InputStream input = new FileInputStream(file)) {
            for (int n; (n = input.read(buffer)) != -1; ) {
                check();
                digest.update(buffer, 0, n);
            }
        }
        StringBuilder hex = new StringBuilder(64);
        for (byte b : digest.digest()) hex.append(Character.forDigit((b >>> 4) & 15, 16)).append(Character.forDigit(b & 15, 16));
        if (!hex.toString().equalsIgnoreCase(expected)) throw new IOException("模型 SHA-256 校验失败");
    }
}
