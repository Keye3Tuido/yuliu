#include <jni.h>
#include <llama.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <memory>
#include <mutex>
#include <string>
#include <vector>

// Model and context stay on the engine executor. No prompt, transcript or token logging.
using Clock = std::chrono::steady_clock;
struct Engine {
    llama_model * model = nullptr;
    llama_context * ctx = nullptr;
    bool organizing = false;
    std::atomic<bool> stopped{false};
    Clock::time_point until;
    ~Engine() { if (ctx) llama_free(ctx); if (model) llama_model_free(model); }
};
static bool expired(void * opaque) {
    auto * e = static_cast<Engine *>(opaque);
    return e->stopped.load() || Clock::now() >= e->until;
}

static void discard_log(ggml_log_level, const char *, void *) {}

extern "C" JNIEXPORT jlong JNICALL Java_io_yuliu_mobile_LocalCorrection_load(JNIEnv * env, jclass, jstring path, jboolean organizing) {
    static std::once_flag init;
    try {
        std::call_once(init, [] { llama_log_set(discard_log, nullptr); llama_backend_init(); });
        auto engine = std::make_unique<Engine>();
        engine->organizing = organizing;
        auto mp = llama_model_default_params();
        mp.n_gpu_layers = 0;
        const char * name = env->GetStringUTFChars(path, nullptr);
        if (!name) return 0;
        engine->model = llama_model_load_from_file(name, mp);
        env->ReleaseStringUTFChars(path, name);
        if (!engine->model) return 0;
        auto cp = llama_context_default_params();
        // Leave room for a Unicode system prompt and generation without growing the legacy context.
        cp.n_ctx = organizing ? 6144 : 1024; cp.n_batch = 512; cp.n_ubatch = 128;
        cp.n_threads = 4; cp.n_threads_batch = 4;
        cp.abort_callback = expired; cp.abort_callback_data = engine.get();
        engine->until = Clock::time_point::max();
        engine->ctx = llama_init_from_model(engine->model, cp);
        return engine->ctx ? reinterpret_cast<jlong>(engine.release()) : 0;
    } catch (...) { return 0; }
}

// Never feed a transcription back as role delimiters. The caller passes ordinary UTF-8, not JNI modified UTF-8.
static std::string infer(Engine * engine, const std::string & prompt, int limit, int ms) {
    engine->until = Clock::now() + std::chrono::milliseconds(ms);
    auto * ctx = engine->ctx;
    const auto * vocab = llama_model_get_vocab(engine->model);
    llama_memory_clear(llama_get_memory(ctx), true);
    const int generated = std::min(limit, 240);
    const int capacity = engine->organizing ? int(llama_n_ctx(ctx)) - generated : 512;
    if (capacity <= 0) return {};
    std::vector<llama_token> ids(capacity);
    int n = llama_tokenize(vocab, prompt.data(), prompt.size(), ids.data(), ids.size(), false, true);
    if (n <= 0 || n > capacity) return {};
    const int batch = int(llama_n_batch(ctx));
    for (int offset = 0; offset < n; offset += batch) {
        if (expired(engine) || llama_decode(ctx, llama_batch_get_one(ids.data() + offset, std::min(n - offset, batch))) != 0) return {};
    }
    std::string out;
    for (int i = 0; i <= generated; ++i) {
        if (expired(engine)) return {};
        float * logits = llama_get_logits_ith(ctx, -1);
        if (!logits) return {};
        llama_token next = std::max_element(logits, logits + llama_vocab_n_tokens(vocab)) - logits;
        if (llama_vocab_is_eog(vocab, next)) return out;
        char piece[512];
        int len = llama_token_to_piece(vocab, next, piece, sizeof(piece), 0, true);
        if (len <= 0 || expired(engine)) return {};
        out.append(piece, len);
        if (out.find("<|im_end|>") != std::string::npos) return out.substr(0, out.find("<|im_end|>"));
        if (i < generated && llama_decode(ctx, llama_batch_get_one(&next, 1)) != 0) return {};
    }
    return {}; // No truncated output.
}

extern "C" JNIEXPORT jbyteArray JNICALL Java_io_yuliu_mobile_LocalCorrection_generate(JNIEnv * env, jclass, jlong handle, jbyteArray bytes, jint limit, jint ms) {
    try {
        auto * engine = reinterpret_cast<Engine *>(handle);
        if (!engine || !bytes || env->GetArrayLength(bytes) > 8192) return nullptr;
        std::string input(env->GetArrayLength(bytes), 0);
        env->GetByteArrayRegion(bytes, 0, input.size(), reinterpret_cast<jbyte *>(input.data()));
        auto result = infer(engine, input, limit, ms);
        if (result.empty()) return nullptr;
        auto * output = env->NewByteArray(result.size());
        if (output) env->SetByteArrayRegion(output, 0, result.size(), reinterpret_cast<const jbyte *>(result.data()));
        return output;
    } catch (...) { return nullptr; }
}

extern "C" JNIEXPORT void JNICALL Java_io_yuliu_mobile_LocalCorrection_release(JNIEnv *, jclass, jlong handle) {
    delete reinterpret_cast<Engine *>(handle);
}
