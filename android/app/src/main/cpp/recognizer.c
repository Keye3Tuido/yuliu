// C API kept behind a single-threaded JNI owner; stream lifetime is per utterance.
#include <jni.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "sherpa-onnx/c-api/c-api.h"

typedef struct {
    const SherpaOnnxOnlineRecognizer *model;
    const SherpaOnnxOnlineStream *stream;
} Engine;

static void fail(JNIEnv *env, const char *message) {
    if (!(*env)->ExceptionCheck(env))
        (*env)->ThrowNew(env, (*env)->FindClass(env, "java/lang/IllegalStateException"), message);
}

// Sherpa returns UTF-8, not the modified UTF-8 expected by NewStringUTF.
static jbyteArray utf8_result(JNIEnv *env, const char *text) {
    if (!text) { fail(env, "未能读取识别结果"); return NULL; }
    jsize size = (jsize)strlen(text);
    jbyteArray out = (*env)->NewByteArray(env, size);
    if (out) (*env)->SetByteArrayRegion(env, out, 0, size, (const jbyte *)text);
    return out;
}

JNIEXPORT jlong JNICALL Java_io_yuliu_mobile_Recognizer_create(
        JNIEnv *env, jclass type, jstring path) {
    const char *root = (*env)->GetStringUTFChars(env, path, NULL);
    if (!root) return 0;
    char encoder[768], decoder[768], joiner[768], tokens[768];
    snprintf(encoder, sizeof(encoder), "%s/encoder.int8.onnx", root);
    snprintf(decoder, sizeof(decoder), "%s/decoder.onnx", root);
    snprintf(joiner, sizeof(joiner), "%s/joiner.int8.onnx", root);
    snprintf(tokens, sizeof(tokens), "%s/tokens.txt", root);
    (*env)->ReleaseStringUTFChars(env, path, root);
    SherpaOnnxOnlineRecognizerConfig cfg = {0};
    cfg.feat_config.sample_rate = 16000;
    cfg.feat_config.feature_dim = 80;
    cfg.model_config.transducer.encoder = encoder;
    cfg.model_config.transducer.decoder = decoder;
    cfg.model_config.transducer.joiner = joiner;
    cfg.model_config.tokens = tokens;
    cfg.model_config.num_threads = 2;
    cfg.model_config.provider = "cpu";
    cfg.model_config.model_type = "zipformer2";
    cfg.decoding_method = "greedy_search";
    Engine *e = calloc(1, sizeof(*e));
    if (e) e->model = SherpaOnnxCreateOnlineRecognizer(&cfg);
    if (!e || !e->model) {
        free(e);
        fail(env, "无法加载本地语音模型");
        return 0;
    }
    return (jlong)(intptr_t)e;
}

static void decode(Engine *e) {
    while (SherpaOnnxIsOnlineStreamReady(e->model, e->stream))
        SherpaOnnxDecodeOnlineStream(e->model, e->stream);
}

JNIEXPORT jbyteArray JNICALL Java_io_yuliu_mobile_Recognizer_feed(
        JNIEnv *env, jclass type, jlong ptr, jshortArray pcm, jint count, jboolean finish) {
    Engine *e = (Engine *)(intptr_t)ptr;
    if (!e || !pcm || count < 0 || count > 1600 || count > (*env)->GetArrayLength(env, pcm)) {
        fail(env, "音频块无效");
        return NULL;
    }
    if (!e->stream) e->stream = SherpaOnnxCreateOnlineStream(e->model);
    if (!e->stream) { fail(env, "无法创建识别流"); return NULL; }
    jshort input[1600];
    float data[1600] = {0};
    if (count) {
        (*env)->GetShortArrayRegion(env, pcm, 0, count, input);
        if ((*env)->ExceptionCheck(env)) return NULL;
        for (int i = 0; i < count; ++i) data[i] = input[i] / 32768.0f;
        SherpaOnnxOnlineStreamAcceptWaveform(e->stream, 16000, data, count);
        decode(e);
    }
    if (finish) {
        // Same 1.5 s of non-real-time tail silence as the desktop decoder.
        const float silence[1600] = {0};
        for (int i = 0; i < 15; ++i) {
            SherpaOnnxOnlineStreamAcceptWaveform(e->stream, 16000, silence, 1600);
            decode(e);
        }
        SherpaOnnxOnlineStreamInputFinished(e->stream);
        decode(e);
    }
    const SherpaOnnxOnlineRecognizerResult *r = SherpaOnnxGetOnlineStreamResult(e->model, e->stream);
    jbyteArray out = utf8_result(env, r ? r->text : NULL);
    if (r) SherpaOnnxDestroyOnlineRecognizerResult(r);
    return out;
}

JNIEXPORT void JNICALL Java_io_yuliu_mobile_Recognizer_clear(
        JNIEnv *env, jclass type, jlong ptr, jboolean destroy) {
    Engine *e = (Engine *)(intptr_t)ptr;
    if (!e) return;
    if (e->stream) SherpaOnnxDestroyOnlineStream(e->stream);
    e->stream = NULL;
    if (destroy) { SherpaOnnxDestroyOnlineRecognizer(e->model); free(e); }
}

JNIEXPORT jlong JNICALL Java_io_yuliu_mobile_SenseVoice_create(
        JNIEnv *env, jclass type, jstring model, jstring tokens) {
    const char *path = (*env)->GetStringUTFChars(env, model, NULL);
    if (!path) return 0;
    const char *vocab = (*env)->GetStringUTFChars(env, tokens, NULL);
    if (!vocab) {
        (*env)->ReleaseStringUTFChars(env, model, path);
        return 0;
    }
    SherpaOnnxOfflineRecognizerConfig cfg = {0};
    cfg.feat_config.sample_rate = 16000;
    cfg.feat_config.feature_dim = 80;
    cfg.model_config.sense_voice.model = path;
    cfg.model_config.sense_voice.language = "auto";
    cfg.model_config.sense_voice.use_itn = 1;
    cfg.model_config.tokens = vocab;
    cfg.model_config.num_threads = 2;
    cfg.model_config.provider = "cpu";
    cfg.decoding_method = "greedy_search";
    const SherpaOnnxOfflineRecognizer *model_ptr = SherpaOnnxCreateOfflineRecognizer(&cfg);
    (*env)->ReleaseStringUTFChars(env, tokens, vocab);
    (*env)->ReleaseStringUTFChars(env, model, path);
    if (!model_ptr) fail(env, "无法加载 SenseVoice 模型");
    return (jlong)(intptr_t)model_ptr;
}

JNIEXPORT jbyteArray JNICALL Java_io_yuliu_mobile_SenseVoice_decode(
        JNIEnv *env, jclass type, jlong ptr, jshortArray pcm, jint count) {
    const SherpaOnnxOfflineRecognizer *model = (const SherpaOnnxOfflineRecognizer *)(intptr_t)ptr;
    if (!model || !pcm || count < 1600 || count > 20 * 16000 || count > (*env)->GetArrayLength(env, pcm)) {
        fail(env, "离线识别音频长度无效");
        return NULL;
    }
    // Sherpa requires a single waveform. Copy in blocks without pinning the Java array.
    float *data = malloc((size_t)count * sizeof(*data));
    if (!data) { fail(env, "无法分配离线识别缓冲区"); return NULL; }
    jshort input[1600];
    for (int offset = 0; offset < count; offset += 1600) {
        int n = count - offset < 1600 ? count - offset : 1600;
        (*env)->GetShortArrayRegion(env, pcm, offset, n, input);
        if ((*env)->ExceptionCheck(env)) { free(data); return NULL; }
        for (int i = 0; i < n; ++i) data[offset + i] = input[i] / 32768.0f;
    }
    const SherpaOnnxOfflineStream *stream = SherpaOnnxCreateOfflineStream(model);
    if (!stream) {
        free(data);
        fail(env, "无法创建离线识别流");
        return NULL;
    }
    SherpaOnnxAcceptWaveformOffline(stream, 16000, data, count);
    SherpaOnnxDecodeOfflineStream(model, stream);
    free(data);
    const SherpaOnnxOfflineRecognizerResult *r = SherpaOnnxGetOfflineStreamResult(stream);
    jbyteArray out = utf8_result(env, r ? r->text : NULL);
    if (r) SherpaOnnxDestroyOfflineRecognizerResult(r);
    SherpaOnnxDestroyOfflineStream(stream);
    return out;
}

JNIEXPORT void JNICALL Java_io_yuliu_mobile_SenseVoice_destroy(
        JNIEnv *env, jclass type, jlong ptr) {
    if (ptr) SherpaOnnxDestroyOfflineRecognizer((const SherpaOnnxOfflineRecognizer *)(intptr_t)ptr);
}
