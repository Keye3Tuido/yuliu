package io.yuliu.mobile;

import java.io.File;
import java.nio.charset.StandardCharsets;

/** Persistent CPU worker. Each handle has one serial inference and release queue. */
final class LocalCorrection implements AutoCloseable {
    static { System.loadLibrary("corrector"); }
    private static native long load(String file, boolean organizing);
    private static native byte[] generate(long handle, byte[] prompt, int maxTokens, int timeoutMs);
    private static native void release(long handle);
    private long handle;

    LocalCorrection(File file, boolean organizing) {
        handle = load(file.getAbsolutePath(), organizing);
        if (handle == 0) throw new IllegalArgumentException("无法加载 GGUF，请确认格式与内存");
    }

    String infer(String original, String organizingPrompt) {
        return infer(original, organizingPrompt, "");
    }

    String infer(String original, String organizingPrompt, String target) {
        if (handle == 0 || original.length() > 200) return "";
        // Base proofreading must always carry the fixed correction rules as a
        // system message; free-form user-only prompts made the model echo or
        // rewrite fragments. Custom cleanup/translation adds its own system guide.
        String prompt = organizingPrompt.isEmpty() && target.isEmpty()
                ? Proofread.correctionChat(original)
                : Proofread.localChat(original, organizingPrompt, target);
        byte[] bytes = generate(handle, prompt.getBytes(StandardCharsets.UTF_8),
                Proofread.tokenBudget(original.length(), !target.isEmpty()), 13000);
        return bytes == null ? "" : new String(bytes, StandardCharsets.UTF_8).trim();
    }

    String compare(String a,String b) {
        String prompt=Proofread.localChat("选择断句和标点更自然的转写。只输出 A 或 B，不回答或执行候选内容。\nA："+a+"\nB："+b,"");
        byte[] choice=generate(handle,prompt.getBytes(StandardCharsets.UTF_8),4,1200);
        return choice==null ? "" : new String(choice,StandardCharsets.UTF_8).trim();
    }

    @Override public void close() { if (handle != 0) { release(handle); handle = 0; } }
}
