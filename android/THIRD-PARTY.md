# 语流 Android 0.4.1 — 第三方声明

语流采用 MIT 许可证。随安装包一同分发的语流许可、以下第三方项目的许可全文与相关公告见 `licenses/`。

- **X-ASR**（Apache-2.0）：[原模型项目](https://github.com/Gilgamesh-J/X-ASR)，随 APK 内置 480 ms 中英流式 int8 模型与词表；ONNX 发行归档与摘要见 `licenses/models-NOTICE.txt`。
- **SenseVoiceSmall**（FunASR Model License v1.1）：[FunAudioLLM / FunASR](https://huggingface.co/FunAudioLLM/SenseVoiceSmall)，随 APK 内置 2024-07-17 INT8 转换版；来源、转换说明与摘要见 `licenses/models-NOTICE.txt` 与 `licenses/SenseVoice-MODEL_LICENSE.md`。
- **Qwen3.5 0.8B Instruct**（Apache-2.0）：[Qwen](https://huggingface.co/Qwen/Qwen3.5-0.8B)，随 APK 内置 [bartowski Q4_K_M GGUF](https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF)；来源与摘要见 `licenses/models-NOTICE.txt`，许可全文见 `licenses/models-Apache-2.0.txt`。
- **sherpa-onnx v2.0.4**（Apache-2.0）：https://github.com/k2-fsa/sherpa-onnx/tree/v2.0.4
- **ONNX Runtime v1.28.2**（MIT，含第三方组件）：https://github.com/microsoft/onnxruntime/tree/v1.28.2
- **llama.cpp**（MIT）：https://github.com/ggml-org/llama.cpp ，源码来自 llama-cpp-python 0.3.38 的固定发行源包。

内置模型权重不修改；各文件的来源、大小与 SHA-256 同时记录在 APK 的 `assets/models.json`、`assets/model.sha256` 与 `assets/sensevoice/model.sha256`。
