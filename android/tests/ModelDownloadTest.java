package io.yuliu.mobile;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.*;
import java.net.*;
import java.nio.file.Files;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

/** Host only: deterministic responses on loopback, no model files or Internet access. */
public final class ModelDownloadTest {
    private static final byte[] DATA = new byte[1024 * 1024 + 5];
    private static final int SIZE = DATA.length;
    private static final AtomicInteger active = new AtomicInteger(), peak = new AtomicInteger();
    private static final AtomicInteger ignored = new AtomicInteger(), transientFailures = new AtomicInteger();
    private static final CountDownLatch concurrent = new CountDownLatch(3);
    private static final AtomicReference<Throwable> serverError = new AtomicReference<>();
    private static String base, hash;
    private static File target;

    private static void respond(HttpExchange e) throws IOException {
        String path = e.getRequestURI().getPath();
        String range = e.getRequestHeaders().getFirst("Range");
        if (path.equals("/redirect")) {
            e.getResponseHeaders().set("Location", "/parallel");
            e.sendResponseHeaders(302, -1); return;
        }
        if (path.equals("/parallel")) assert range != null;
        if (path.equals("/ignore")) ignored.incrementAndGet();
        if (path.equals("/once") && transientFailures.getAndIncrement() == 0) {
            e.sendResponseHeaders(503, -1); return;
        }
        if (path.startsWith("/unsupported/") && range != null) {
            e.sendResponseHeaders(Integer.parseInt(path.substring("/unsupported/".length())), -1); return;
        }
        if (range == null || path.equals("/ignore") || (path.equals("/mixed") && !range.startsWith("bytes=0-"))) {
            e.sendResponseHeaders(200, SIZE); e.getResponseBody().write(DATA); return;
        }
        String[] bounds = range.substring("bytes=".length()).split("-");
        int start = Integer.parseInt(bounds[0]), end = Integer.parseInt(bounds[1]), count = end - start + 1;
        String value = "bytes " + start + "-" + end + "/" + SIZE;
        if (path.equals("/wrong")) value = "bytes 1-" + end + "/" + SIZE;
        if (path.equals("/total")) value += "0";
        if (!path.equals("/missing")) e.getResponseHeaders().set("Content-Range", value);
        boolean truncate = path.equals("/short"), extra = path.equals("/extra");
        e.sendResponseHeaders(206, truncate || extra ? 0 : count);
        if (path.equals("/parallel")) {
            peak.accumulateAndGet(active.incrementAndGet(), Math::max);
            concurrent.countDown();
            try { assert concurrent.await(4, TimeUnit.SECONDS) : "did not overlap"; }
            catch (InterruptedException ex) { throw new AssertionError(ex); }
        }
        try {
            OutputStream body = e.getResponseBody();
            if (path.equals("/corrupt")) body.write(new byte[count]);
            else if (path.equals("/slow")) {
                for (int i = start; i <= end; i += 4096) {
                    body.write(DATA, i, Math.min(4096, end - i + 1)); body.flush();
                    try { Thread.sleep(25); } catch (InterruptedException ex) { return; }
                }
            } else body.write(DATA, start, truncate ? count - 1 : count);
            if (extra) body.write(1);
        } finally {
            if (path.equals("/parallel")) active.decrementAndGet();
        }
    }

    private static void fetch(String... paths) throws Exception {
        String[] urls = Arrays.stream(paths).map(s -> base + s).toArray(String[]::new);
        List<String> phases = new ArrayList<>();
        long[] last = {0};
        new ModelDownload().fetch(urls, target, SIZE, hash, (bytes, phase) -> {
            assert bytes >= 0 && bytes <= SIZE;
            assert bytes >= last[0] || phase.equals("正在重试");
            last[0] = bytes;
            phases.add(phase);
        });
        assert last[0] == SIZE && phases.get(phases.size()-1).equals("正在校验");
        if (paths.length > 1) assert phases.contains("正在重试");
        assert Arrays.equals(DATA, Files.readAllBytes(target.toPath()));
        Files.delete(target.toPath());
    }

    private static void cancellation() throws Exception {
        ModelDownload task = new ModelDownload();
        CountDownLatch busy = new CountDownLatch(1);
        FutureTask<Void> run = new FutureTask<>(() -> {
            task.fetch(new String[]{base+"/slow"}, target, SIZE, hash, (n, phase) -> { if (n > 0) busy.countDown(); });
            return null;
        });
        new Thread(run).start();
        assert busy.await(4, TimeUnit.SECONDS);
        long start = System.nanoTime();
        task.cancel();
        assert System.nanoTime() - start < 250_000_000L;
        try { run.get(2, TimeUnit.SECONDS); throw new AssertionError("cancelled transfer succeeded"); }
        catch (ExecutionException e) { assert e.getCause() instanceof IOException; }
        assert !target.exists();
        assert Thread.getAllStackTraces().keySet().stream().noneMatch(t -> t.getName().equals("model-download") && t.isAlive());
    }

    public static void main(String[] args) throws Exception {
        if (!ModelDownloadTest.class.desiredAssertionStatus()) throw new IllegalStateException("Use java -ea");
        new Random(7).nextBytes(DATA);
        hash = String.format(Locale.ROOT, "%064x", new java.math.BigInteger(1, MessageDigest.getInstance("SHA-256").digest(DATA)));
        File stage = Files.createTempDirectory("model-download-").toFile();
        target = new File(stage, "test.bin");
        HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        ExecutorService handlers = Executors.newCachedThreadPool();
        server.setExecutor(handlers);
        server.createContext("/", e -> {
            try { respond(e); }
            catch (IOException disconnected) { /* Expected when the client rejects a response. */ }
            catch (Throwable t) { serverError.compareAndSet(null, t); }
            finally { e.close(); }
        });
        server.start();
        base = "http://127.0.0.1:" + server.getAddress().getPort();
        try {
            fetch("/redirect"); assert peak.get() == 3;
            fetch("/ignore"); assert ignored.get() == 1;
            for (int status : new int[]{400, 405, 416, 501}) fetch("/unsupported/" + status);
            fetch("/mixed"); fetch("/once");
            fetch("/wrong", "/ok"); fetch("/corrupt", "/ok");
            for (String path : new String[]{"/missing", "/total", "/wrong", "/extra", "/short", "/corrupt"}) {
                try { fetch(path); throw new AssertionError("accepted " + path); }
                catch (IOException expected) { assert !target.exists(); }
            }
            HttpURLConnection old = ModelNetwork.download(base + "/ok");
            try { assert old.getResponseCode() == 200; } finally { old.disconnect(); }
            cancellation();
            assert stage.list().length == 0;
            if (serverError.get() != null) throw new AssertionError(serverError.get());
            System.out.println("PASS: three ranges, redirects, fallback, retries, byte counts, invalid responses, digest and cancellation");
        } finally {
            server.stop(0); handlers.shutdownNow();
            Files.deleteIfExists(target.toPath()); Files.deleteIfExists(stage.toPath());
        }
    }
}
