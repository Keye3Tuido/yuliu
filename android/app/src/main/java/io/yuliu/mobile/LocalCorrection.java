package io.yuliu.mobile;

import java.io.File;
import java.nio.charset.StandardCharsets;

/** Persistent CPU worker, confined to the same executor as the speech engine. */
final class LocalCorrection implements AutoCloseable {
    static { System.loadLibrary("corrector"); }
    private static native long load(String file);
    private static native byte[] generate(long handle, byte[] prompt, int maxTokens, int timeoutMs);
    private static native void release(long handle);
    private long handle;

    LocalCorrection(File file) {
        handle = load(file.getAbsolutePath());
        if (handle == 0) throw new IllegalArgumentException("无法加载 GGUF，请确认格式与内存");
    }

    // The desktop guide supplies possible homophones, not an unconditional replacement.
    private static final String[][] HINTS = {
        {"在座", "在做"},
        {"他门", "他们"},
        {"因该", "应该"},
        {"方按", "方案"}
    };

    String infer(String original) {
        if (handle == 0 || original.length() > 200) return "";
        String text = original.replace("<|", "＜|");
        String suggestion = text;
        for (String[] rule : HINTS) suggestion = suggestion.replace(rule[0], rule[1]);
        String request = suggestion.equals(text)
                ? "改正句子中的中文错别字，直接给正确句子：" + text
                : "以下是原文与自动勘误候选。只输出最通顺的句子。\n原文：" + text + "\n候选：" + suggestion + "\n答案：";
        String prompt = "<|im_start|>user\n" + request
                + "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n";
        byte[] bytes = generate(handle, prompt.getBytes(StandardCharsets.UTF_8),
                Math.min(240, Math.max(40, 2 * original.length() + 24)), 13000);
        return bytes == null ? "" : new String(bytes, StandardCharsets.UTF_8).trim();
    }

    @Override public void close() { if (handle != 0) { release(handle); handle = 0; } }
}
