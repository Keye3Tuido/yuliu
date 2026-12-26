# 许可与第三方声明

语流的应用代码采用根目录 [LICENSE](../LICENSE) 中的 MIT License。模型文件、模型运行时二进制和 Python 依赖不在本仓库中，以下组件按各自许可提供；本文件是工程记录，不构成法律意见。

## 模型与模型运行时

| 组件 | 用途 | 许可 | 来源 |
| --- | --- | --- | --- |
| X-ASR-zh-en（480 ms streaming Zipformer transducer，int8，带标点） | 离线流式中英识别 | Apache-2.0 | 上游 https://github.com/Gilgamesh-J/X-ASR；官方 sherpa-onnx asr-models 发布包；按文件镜像用于 Range 下载，SHA-256 固定在 src/yuliu/models.py |
| SenseVoiceSmall（2024-07-17 INT8） | 普通话、英语、粤语、日语、韩语整句识别 | [FunASR Model License v1.1](../android/licenses/SenseVoice-MODEL_LICENSE.md) | [FunAudioLLM / FunASR, Alibaba Group](https://huggingface.co/FunAudioLLM/SenseVoiceSmall) · [sherpa-onnx 转换来源](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html) |
| sherpa-onnx 2.0.4 | ASR 推理运行时（PyPI wheel） | Apache-2.0 | https://github.com/k2-fsa/sherpa-onnx |
| Qwen3.5 0.8B Instruct GGUF Q4_K_M（bartowski 量化） | 离线保守纠错 | Apache-2.0 | https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF；基座 Qwen/Qwen3.5-0.8B |
| llama.cpp b13710（Windows x64 CPU 与 macOS arm64 官方二进制） | 本机 llama-server 推理 | MIT | https://github.com/ggml-org/llama.cpp/releases/tag/b13710；压缩包内附带的 LLVM/OpenMP 等第三方许可文件随包保留 |

模型权重不随 Git 仓库分发。Windows、macOS 与 Android 完整包均内置三套权重，附[模型来源](../android/licenses/models-NOTICE.txt)、[五语模型许可](../android/licenses/SenseVoice-MODEL_LICENSE.md)与 [Apache-2.0](../android/licenses/models-Apache-2.0.txt)。桌面包将许可放在 bundled-models/licenses 下，构建及启动准备时校验固定 SHA-256；模型升级必须同时更新目录中的版本、大小、摘要和本表。模型名称与许可以各上游仓库当前版本为准。

## Python 与系统依赖（运行/构建）

| 组件 | 许可（上游声明） | 说明 |
| --- | --- | --- |
| PySide6 / Qt 6 | LGPL-3.0（或 GPL / 商业许可） | UI；分发应用时需遵守 LGPL 的动态链接、替换库与许可告知要求 |
| pynput | LGPL-3.0 | 全局键鼠监听；macOS 文字合成 |
| sherpa-onnx | Apache-2.0 | 离线流式 ASR |
| NumPy | BSD-3-Clause | 数组、重采样、音频样本 |
| sounddevice | MIT | PortAudio 绑定；wheel 内含 PortAudio（MIT） |
| uiautomation、comtypes | Apache-2.0（uiautomation）、MIT（comtypes） | 仅 Windows；读取焦点、只读与密码属性 |
| PyObjC（ApplicationServices、Quartz） | MIT | 仅 macOS；辅助功能 API |
| PyInstaller（开发/发布工具） | GPL-2.0-or-later，带 bootloader 例外 | 仅打包阶段，不改变应用代码许可 |
| pytest | MIT | 仅测试 |
| GitHub Actions（官方 actions/*）与 softprops/action-gh-release | MIT（各仓库） | 仅 CI/发布工作流使用，不随应用运行时分发 |

**发布安装包前**应根据实际随包分发的内容生成完整的第三方许可包（尤其是 PySide6 的 LGPL 文本、Qt 插件、模型/运行时许可证原文），并在“关于/许可”中提供查看方式。当前仓库提供的是上述工程清单，不替代发布时的合规核对。

## 设计与代码来源

本项目没有复制 VoiceInk（GPL-3.0）、Handy 或其他参考项目的代码。竞品调研中的公有概念（如流式预览、光标附近气泡、端侧修正、失败回退原文）只作为产品与架构参考，来源见 [先行调研](01-research.md) 与 [ADR 0002](adr/0002-fork-and-model-strategy.md)。本项目实现了自己的状态机、差异写入逻辑、守卫、UI 与脚本，并按上述依赖许可使用第三方库。v0.2 的开机自启使用 Python 标准库（winreg / plistlib / launchctl），没有新增第三方依赖。若未来 fork 其他项目，必须保留其 LICENSE、版权与 NOTICE，并明确标注修改部分。

## 用户自定义模型

当前客户端隐藏自定义服务和模型入口，不再使用旧服务。此前通过第三方下载或自行导入的模型不随语流分发。
