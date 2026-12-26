package io.yuliu.mobile;

import java.util.Locale;

/** Worker threads only publish counters. The visible activity samples them at a fixed rate. */
final class TransferProgress {
    private String phase = "正在连接";
    private long bytes, total, sampleBytes, sampleTime, lastChange;
    private double speed;

    synchronized void update(long received, long expected, String stage) {
        update(received, expected, stage, System.nanoTime() / 1_000_000);
    }

    synchronized void update(long received, long expected, String stage, long now) {
        if (!phase.equals(stage) || received < bytes || sampleTime == 0) {
            sampleTime = lastChange = now;
            sampleBytes = received;
            speed = 0;
        }
        if (received != bytes) lastChange = now;
        bytes = received;
        total = expected;
        phase = stage;
        if (now - sampleTime >= 750) {
            double rate = (bytes - sampleBytes) * 1000.0 / (now - sampleTime);
            speed = speed == 0 ? rate : 0.65 * speed + 0.35 * rate;
            sampleBytes = bytes;
            sampleTime = now;
        }
    }

    synchronized String phase() { return phase; }

    synchronized int percent() {
        if (total <= 0 || !(phase.equals("正在下载") || phase.equals("正在导入") || phase.equals("正在解压"))) return -1;
        return (int)Math.min(100, bytes * 100 / total);
    }

    synchronized String detail(long now) {
        if (phase.equals("正在取消")) return "正在停止任务，原模型将保留";
        if (phase.contains("校验") || phase.contains("试运行")) return "文件已接收，验证通过后才会启用";
        String amount = total > 0 ? String.format(Locale.ROOT,"%.1f / %.1f MB",bytes / 1e6,total / 1e6)
                                  : String.format(Locale.ROOT,"%.1f MB",bytes / 1e6);
        long idle = (now - lastChange) / 1000;
        if (idle >= 5 && !phase.equals("正在导入") && !phase.equals("正在解压")) return amount + "  ·  等待响应 " + idle + " 秒";
        if (speed > 0) return amount + String.format(Locale.ROOT,
                speed >= 1e6 ? "  ·  %.1f MB/s" : "  ·  %.0f KB/s", speed >= 1e6 ? speed / 1e6 : speed / 1000);
        return amount + "  ·  请保持应用在前台";
    }
}
