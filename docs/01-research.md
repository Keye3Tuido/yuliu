# 语流 / Yuliu 先行调研：离线流式语音输入与本地文本修正

> 证据截止日：2026-12-25；文内链接均在当日访问。产品判断以官方发布说明、当前主分支源码和模型页为准；VoiceInk 源码核查到提交 `83c3e45`，Handy 的 `Cargo.toml` 标注版本 `0.10.3`。主分支可能领先已发布版本，公开文档与代码冲突时下文会指出。本文不构成法律意见。

## 1. 范围与结论

本文比较直接服务桌面听写的开源应用、可复用的 ASR 运行时与模型，以及本地 LLM 文本整理路径。Handy、VoiceInk 和 whisper.cpp 代表 Whisper 系与“录音后转写”的成熟路线；sherpa-onnx 与 X-ASR 代表原生流式声学模型路线；“光标旁悬浮”另取 OpenSuperWhisper、OpenWhispr、Vibe XASR 作参照。

1. **X-ASR-zh-en 值得作为首版主候选，但应把“480 ms”当作模型分块规格，而不是端到端延迟承诺。** 它是面向中英的原生流式 Zipformer transducer，原生输出标点与英文大小写，经 sherpa-onnx 部署，Apache-2.0 许可（[X-ASR 仓库][xasr-repo]，2026-12-25）。官方演示的 480 ms/int8/单线程样例给出 RTF 0.036，但硬件未注明、只测了短样例，且技术报告仍标为待发布（[sherpa-onnx X-ASR 文档][sherpa-xasr]，2026-12-25）。
2. **“能流式、悬浮、调用 LLM”已经不是差异点。** Handy 自 0.9.0 起支持原生流式模型与实时预览（[Handy 0.9.0 发布说明][handy-release-090]，2026-12-25）；VoiceInk 已有多供应商实时流式和内置本地 Refine（[实时支持源码][voiceink-realtime]，2026-12-25）；OpenSuperWhisper 已有跟随光标的录音气泡和内置 Qwen 文本整理（[OpenSuperWhisper README][opensw-readme]，2026-12-25）。
3. **真正稀缺的是“把不断修正的识别结果安全地原地写进任意应用的输入框”，尤其是中文。** 本轮检查的应用里，Handy、VoiceInk、OpenSuperWhisper 的实时文本主要在自己的 HUD 中显示，停止后才交付最终文本；明确说明会逐字写入前台光标、并用退格回滚假设的，是 X-ASR 团队自己的 Vibe XASR Windows 说明（[Vibe XASR Windows README][xasr-win]，2026-12-25）。这比做一个流式预览气泡更难，也更有产品辨识度。
4. **本地 LLM 修正应放在最终化或稳定停顿之后，不阻塞原始文本。** 小型模型已经能完成口语清理：VoiceInk Refine Mini 是 Qwen3.5-0.8B 的微调，4-bit MLX 权重约 0.42 GB，但只支持英、法、德、西、波兰五种语言，不含中文（[VoiceInk Refine Mini 模型卡][voiceink-mini-hf]，2026-12-25）。语流若采用 Qwen 小模型，需要用中文听写语料自行评测或微调，并保留原文回退。
5. **许可证决定了哪些代码能直接搬。** Handy、whisper.cpp、llama.cpp、OpenWhispr、OpenSuperWhisper 为 MIT；sherpa-onnx、X-ASR、Qwen 基座为 Apache-2.0；VoiceInk 为 GPL-3.0。对计划采用 MIT 的应用代码，不应复制 VoiceInk 源码；其 Refine V1 权重还是不同于 Apache-2.0 的自定义许可（[VoiceInk LICENSE][voiceink-license]、[Refine V1 模型卡][voiceink-v1-hf]，2026-12-25）。

## 2. 对比表

### 2.1 产品定位、ASR 路径与触发

| 项目 | 定位与平台 | ASR 路线 | 触发方式 | 许可证 |
| --- | --- | --- | --- | --- |
| **Handy** | 跨平台离线听写桌面应用，Windows / macOS / Linux；Tauri、Rust、React（[README][handy-readme]，2026-12-25） | 以 transcribe.cpp 为主，读取 GGUF 权重；可选 Whisper 系、Parakeet、Nemotron、Qwen3-ASR 等；是否增量解码由模型能力决定（[Cargo.toml][handy-cargo]、[转写策略][handy-policy]，2026-12-25） | 可配置全局快捷键：按住后松开、点按切换，或仅按住/仅切换；也有 CLI 控制参数（[README][handy-readme]，2026-12-25） | MIT（[LICENSE][handy-license]，2026-12-25） |
| **VoiceInk** | 原生 macOS 听写与 AI 增强，macOS 15+；Swift（[README][voiceink-readme]，2026-12-25） | 本地 Whisper（whisper.cpp）、Parakeet（FluidAudio）、transcribe.cpp 的本地 GGUF 模型、Apple Speech；另有多种云端模型（[模型注册表][voiceink-registry]，2026-12-25） | 可配置键盘或鼠标快捷键，支持按住说话（[README][voiceink-readme]，2026-12-25） | GPL-3.0（[LICENSE][voiceink-license]，2026-12-25） |
| **OpenSuperWhisper** | macOS 14+、Apple Silicon 与 Intel 的社区维护分支（My-Monkeys，源自 Starmel）（[README][opensw-readme]，2026-12-25） | 本地 Parakeet（FluidAudio）、Whisper（whisper.cpp）、SenseVoice（sherpa-onnx）、Apple Speech；另有 Remote 服务（[README][opensw-readme]，2026-12-25） | 键组合、单个修饰键、鼠标键；支持按住或点按两次（[README][opensw-readme]，2026-12-25） | MIT（[README][opensw-readme]，2026-12-25） |
| **OpenWhispr** | macOS / Windows / Linux；听写、笔记、会议、AI 助手一体化；Electron + React（[README][openwhispr]，2026-12-25） | 本地 Ribbon 1、Whisper、Parakeet、Cohere Transcribe 等，或云端；技术栈含 whisper.cpp、sherpa-onnx、Core ML、ONNX Runtime、llama.cpp（[README][openwhispr]，2026-12-25） | 全局快捷键，自动粘贴到当前应用（[README][openwhispr]，2026-12-25） | MIT（[README][openwhispr]，2026-12-25） |
| **Vibe XASR** | X-ASR 团队的第一方桌面应用；macOS 15+；Windows 为早期预览（[X-ASR 仓库][xasr-repo]，2026-12-25） | 中英流式 Zipformer2 transducer，sherpa-onnx 在线识别、greedy 解码；VAD 为 Silero 或 FireRed；Windows 移植说明默认 960 ms（[Windows README][xasr-win]，2026-12-25） | 全局热键按住说话；有“说完整段再插入”“边说边打字”“OnCall 常开”三种模式（[X-ASR 仓库][xasr-repo]、[Windows README][xasr-win]，2026-12-25） | 模型与仓库根为 Apache-2.0（[LICENSE][xasr-license]，2026-12-25）；应用各构建目录的许可范围需单独核实 |

whisper.cpp 与 sherpa-onnx 是推理运行时，X-ASR-zh-en 是声学模型，Qwen 是文本生成模型，llama.cpp 是文本推理运行时。它们本身没有触发按键、悬浮提示或听写应用逻辑，因而在技术依据中比较，不作为完整竞品列入下表。

### 2.2 流式呈现、悬浮提示与本地文本整理

| 项目 | 流式上屏与悬浮提示 | 本地 LLM 修正 |
| --- | --- | --- |
| **Handy** | 兼容流式模型时，Live overlay 在说话中显示 `committed`（固定前缀）和 `tentative`（暂可改写尾部）；0.9.0 起对兼容模型默认启用。浮窗位于鼠标所在显示器的顶部或底部，不锚定文本插入光标。Linux 默认关闭该浮窗，防止抢焦点导致粘贴失败（[发布说明][handy-release-090]、[实时状态定义][handy-transcription]、[overlay 源码][handy-overlay]、[README][handy-readme]，2026-12-25） | 可选。只对最终文本做后处理：macOS ARM64 可走端侧 Apple Intelligence；Custom 提供方是 OpenAI 兼容端点，默认 `http://localhost:11434/v1`，可由用户运行本地服务；其余内置提供方多为云 API。60 秒超时、空回复或错误时回退并粘贴原文；启用后流式浮窗会显示 Polishing（[设置源码][handy-settings]、[处理源码][handy-actions]，2026-12-25） |
| **VoiceInk** | 当前主分支支持流式预览，本地与云提供方均可；说话期间在 Notch 或 Mini 录制面板中显示 partial transcript，停止时流式服务返回最终文本给交付链路。所查代码未见按文本光标锚定（[流式服务][voiceink-stream]、[Notch 视图][voiceink-notch]、[Mini 视图][voiceink-mini]，2026-12-25） | 有。Apple silicon 上可下载 VoiceInk Refine，内置 MLX 推理；另有 Ollama、本地 CLI 和自定义提供方。Refine Mini 为 Qwen3.5-0.8B 微调、4-bit 约 0.42 GB；Refine V1 为 Qwen3.5-2B、自定义许可（[Refine 模型定义][voiceink-refine-model]、[Ollama 服务][voiceink-ollama]、[Mini 模型卡][voiceink-mini-hf]、[V1 模型卡][voiceink-v1-hf]，2026-12-25） |
| **OpenSuperWhisper** | Parakeet 在录音气泡里逐字显示；气泡可位于文本光标附近、屏幕边缘、刘海处或拖动位置。光标模式尝试读取 Accessibility 光标矩形，AX 请求硬超时 0.5 秒，取不到时回退到鼠标位置；气泡底边锚定，内容变高时向上长；无按钮时点击穿透（[README][opensw-readme]、[FocusUtils][opensw-focus]、[IndicatorWindowManager][opensw-indicator]，2026-12-25） | 有。可选 Apple Intelligence、内置 Qwen2.5 1.5B 或 7B、本机 Ollama 或 OpenAI 兼容端点；内置模型一次下载、无需另起服务。模型失败或复读指令时仍粘贴原始听写（[README][opensw-readme]，2026-12-25） |
| **OpenWhispr** | 全局快捷键听写并自动粘贴；README 描述的悬浮面板主要是 AI 助手回答在无可写光标时的输出位置。听写过程中是否实时预览，本轮未从 README 核实，**待核实**（[README][openwhispr]，2026-12-25） | 有。本地 AI 模型包括 OpenWhispr Text Edit、Qwen、Gemma、LFM，技术栈含 llama.cpp；同时提供云模型与托管服务（[README][openwhispr]，2026-12-25） |
| **Vibe XASR** | 有直接上屏。Windows 说明：`type` 模式逐字发送到光标，假设修正时用退格差异更新；`oncall` 为常驻 VAD 分段，置顶无边框浮层显示实时文字。macOS 版也列出插入、流式、OnCall 三模式（[Windows README][xasr-win]、[X-ASR 仓库][xasr-repo]，2026-12-25） | 根 README 只列可选的云端 AI Polish（Beta，默认关闭），未见本地 LLM 修正说明（[X-ASR 仓库][xasr-repo]，2026-12-25） |

表中链接的访问日期均为 2026-12-25。两个事实需要分开看：**“识别过程持续返回部分结果”** 与 **“把部分结果持续写入任意应用”** 是两层产品能力；前者已是 Handy、VoiceInk、OpenSuperWhisper 的共同能力，后者仅有 Vibe XASR 的说明作直接先例。

## 3. 可借鉴设计

### 3.1 先定义“已定前缀 + 尾部”的输出契约

原生流式识别返回的是不断改写的文本，并非只增不改的字符串。Handy 的适配层把每次结果显式暴露为 `committed`（追加式、无闪烁的稳定前缀）和 `tentative`（模型仍可能改写的尾部），浮窗分别渲染两部分（[实时状态定义][handy-transcription]、[LiveSession 回调][handy-live]、[浮窗组件][handy-overlay-ui]，2026-12-25）。语流的 ASR 适配层也应产出这两个字段；X-ASR 只提供当前结果字符串时，需要在应用层比较前后两次结果并算出稳定前缀。直接原地改写输入框时，应只更新“语流自己写入的尾部”，不要触碰已定前缀、用户此前的文字或光标之外的内容。

### 3.2 句尾判定在解码器外完成

X-ASR 的在线解码器不判断用户何时说完。第一方 live demo 明确用 VAD 的“语音→静音”下降沿提交句子，而不是依赖 VAD 内部 segment 队列：VAD 一检测到语音，就重放 onset preroll 补回句首；确认停顿后补 trailing silence 再 finalize，且 tail pad 不短于模型分块，避免尾字丢失（[X-ASR live demo][xasr-live-demo]，2026-12-25）。仓库说明中的默认示例是 0.7 秒最短静音、0.7 秒 preroll、1.0 秒 tail pad；Windows 移植采用 VAD + ASR endpoint、300 ms preroll，并在 CJK 字之间去掉多余空格（[Windows README][xasr-win]，2026-12-25）。这些是示例默认值，不是普适最优值。语流应同时处理两种终点：句中停顿用于分段提交，松键用于立即收尾；两者都要经过尾部补齐而不重复出声。

### 3.3 原地流式写入需要“差异回滚 + 会话所有权”

Vibe XASR 的 Windows 实现说明提供了同类先例：流式模式逐字符写入，识别假设变化时发送退格，并用 `SendInput` 的 Unicode 事件输入。它同时以低级键盘钩子监听按住/松开，用 WASAPI 采集音频；`oncall` 才用置顶、不激活、点击穿透的浮层（[Windows README][xasr-win]，2026-12-25）。这说明技术可行，但说明文档不是稳定性证明。原地写入会碰到目标应用的撤销栈、自动补全、输入法组合态和异步事件处理；因此需要保留“稳定片段”回退模式，并把写入范围限制在本会话、在用户键鼠或焦点变化时立即冻结。多数成熟竞品选择只在自己的 HUD 中显示部分结果（见 2.2），本身说明了直接改写的兼容成本。

### 3.4 光标悬浮应是分层回退，而非单一坐标

OpenSuperWhisper 的可借鉴点是把锚点做成能力探测：先尝试当前文本控件的 caret rect，只有在能取到有效矩形时才定位到光标；查询带 0.5 秒硬超时，避免卡住的目标应用阻塞全局热键线程；取不到时回退到鼠标位置，另有屏幕边缘、刘海和用户拖动位置（[FocusUtils][opensw-focus]、[IndicatorWindowManager][opensw-indicator]，2026-12-25）。Handy 的降级更简单：浮窗固定在鼠标所在显示器的上缘或下缘，Linux 上宁可默认关闭也不冒抢焦点的风险（[overlay 源码][handy-overlay]、[README][handy-readme]，2026-12-25）。语流可据此定级：有效文本光标 → 鼠标位置 → 当前屏幕固定边角；任何一级超时都继续降级，状态指示窗口不取得键盘焦点。

### 3.5 本地 LLM 放在最终化之后，原结果始终可回退

Handy 在流式识别结束后才进入 LLM 阶段，显示 Polishing；调用方对后处理设 60 秒超时，空结果、错误或超时都标记失败并继续粘贴原始转录（[处理源码][handy-actions]，2026-12-25）。OpenSuperWhisper 也明确，模型失败、行为异常或重复指令时按原话粘贴（[README][opensw-readme]，2026-12-25）。VoiceInk 的实时预览在录音阶段显示原始 ASR，停止后才返回最终文本；增强请求默认 7 秒超时并默认重试一次（[流式服务][voiceink-stream]、[请求设置][voiceink-timeout]，2026-12-25）。这些实践支持语流把修正做成异步候选，而不是监听每个 partial token 并反复改写。

### 3.6 用确定性规则保住用户词汇，再让模型做保守润色

Handy 有自定义词和 LLM 后处理钩子；VoiceInk 有个性化词典和替换；OpenSuperWhisper 把词典、纠错规则、标点命令、片段（snippets）置于 AI 格式化之外，并说明片段在 AI 格式化之后展开，确保用户写下的文本原样出现（[Handy README][handy-readme]、[VoiceInk README][voiceink-readme]、[OpenSuperWhisper README][opensw-readme]，2026-12-25）。这提示语流：名称、数字、否定词、单位等高风险内容先由确定性的词典/规则保护和校验；模型只处理低风险的口语清理、重复词、断句与标点。LLM 输出若改变这些受保护片段、意义或语言，应退回原文。

### 3.7 模型能力协商与失败回退

Handy 的策略枚举按模型能力选择：原生流式 → 按停顿切块边录边解 → 停止后批量；流式识别空结果或 finalize 失败时再回退批量识别（[转写策略][handy-policy]、[LiveSession][handy-live]，2026-12-25）。VoiceInk 也以模型的 `supportsStreaming` 决定实时功能是否可用（[实时支持源码][voiceink-realtime]，2026-12-25）。语流应把“分块大小、int8/fp32、是否有标点、是否支持流式”放在模型适配器元数据里，而不是散落在 UI 分支；当 480 ms 流式结果为空或超时，允许回退到 960 ms 或离线 X-ASR，而不是卡住输入框。

## 4. 技术选型依据

### 4.1 X-ASR-zh-en + sherpa-onnx：与低延迟中英听写最匹配的候选

X-ASR-zh-en 是基于 icefall/k2 的 Zipformer transducer，约 0.16B 参数，支持约一百万小时数据训练的中英识别（训练量是作者自述）；同一模型家族提供离线与真正流式解码，流式分块为 160、480、960、1920 ms，并支持标点和英文大小写（[X-ASR README][xasr-repo]、[Hugging Face 模型卡][xasr-hf]，2026-12-25）。许可证为 Apache-2.0（[LICENSE][xasr-license]，2026-12-25）。

运行时 sherpa-onnx 为 Apache-2.0（[GitHub 仓库][sherpa-repo]，2026-12-25）。它已正式导出并提供四种分块、带/不带标点、int8/fp32 的流式模型（[官方 X-ASR 文档][sherpa-xasr]，2026-12-25）。实现时有三个直接结论：

- **建议优先验证 int8、480 ms、带标点版本。** 官方说明 int8 明显更小更快，fp32 略准；480 ms 位于 160 ms 与 960 ms 之间，是延迟与精度的折中候选，但仍应以实测决定默认值。首版应同时保留 960 ms 作为低误识/低负载回退（[sherpa-onnx X-ASR 文档][sherpa-xasr]、[X-ASR 部署说明][xasr-deploy]，2026-12-25）。第一方 Vibe XASR 的 Windows 说明默认选的是 960 ms，因此不能仅凭“480 ms 是新发布档位”就替用户作决定（[Windows README][xasr-win]，2026-12-25）。
- **标点已随模型输出，不必再叠一个中文在线标点模型。** sherpa-onnx 当前公开的在线标点模型是仅英语的 CNN-BiLSTM（`sherpa-onnx-online-punct-en-2024-08-06`）；中英 CT-Transformer 标点模型通过离线接口提供，并非同一在线接口（[标点模型文档][sherpa-punct]，2026-12-25）。因此对中文流式路径，使用 X-ASR 的 punct 权重比先出无标点文本、再等一个独立模型更直接，也少一次延迟与标点改写。
- **运行时只处理 16 kHz 单声道 PCM；线程越多不一定越低延迟。** 部署说明要求 16 kHz、单声道、有符号 int16 PCM；建议从单线程或少量线程测起，增加线程主要提升吞吐，单路延迟需实测（[X-ASR 部署说明][xasr-deploy]，2026-12-25）。

#### 公开的厂商评测说明分块并不是越小越好

GitHub README 的 greedy search 结果如下；WER/CER 单位为百分比，越低越好（[X-ASR README 的 Evaluation][xasr-repo]，2026-12-25）：

| 模式 | 分块 | LibriSpeech clean | LibriSpeech other | GigaSpeech | WenetSpeech net | WenetSpeech meeting |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 流式 | 160 ms | 3.49 | 8.75 | 10.32 | 8.72 | 10.47 |
| 流式 | 480 ms | 2.99 | 7.36 | 9.70 | 7.46 | 9.11 |
| 流式 | 960 ms | 2.87 | 6.77 | 9.59 | 6.97 | 8.40 |
| 流式 | 1920 ms | 2.75 | 6.33 | 9.43 | 6.58 | 7.88 |
| 离线 | — | 2.56 | 5.56 | 9.17 | 5.83 | 7.06 |

这组自报数据中，480 ms 比 160 ms 明显更准；480→960 ms 的增益缩小；离线最好。**这些是英文朗读和中文公开测试集上的结果，不等于中英混说、会话语速、噪声和真实麦克风的听写准确率；也不是独立复现。**同一模型的 Hugging Face 模型卡在 2026-12-25 仍列出不同数值：480 ms 为 3.14 / 7.57 / 9.77 / 7.38 / 9.31，离线为 2.69 / 5.76 / 9.23 / 5.96 / 7.20（[Hugging Face 模型卡][xasr-hf]，2026-12-25）。两处公开页面对应哪个权重版本尚未说明，标记为**待核实**；对外引用应固定版本，不能混用。技术报告链接仍写着 “Coming Soon”，意味着训练与评测细节尚未公开（[X-ASR README][xasr-repo]，2026-12-25）。

#### CPU、RTF 与体积：样本很快，但不能直接当 SLA

sherpa-onnx 文档给出 480 ms、int8、带标点的实际命令输出：一次创建识别器耗时 1.13888 秒；对 10 秒音频、单线程识别耗时 0.36 秒，RTF = 0.36 / 10 = 0.036。RTF 是“计算耗时 / 音频时长”，小于 1 表示快于实时；相同值越低越好。同一页列出可下载的流式 int8 带标点归档 134 MB，fp32 带标点归档 584 MB；下载展开的 480 ms int8 样例显示 `encoder.int8.onnx` 148 MB、`decoder.onnx` 11 MB、`joiner.int8.onnx` 2.5 MB，另有词表与 BPE 文件（[sherpa-onnx X-ASR 文档][sherpa-xasr]，2026-12-25）。

用这个 CPU 样例的 RTF 做线性估算，480 ms 音频的纯计算均值约 17 ms；但首次可见文字理论上至少要先累积一个 480 ms 音频块，再加计算、特征、排队、IPC 和 UI 调度。模型创建耗时也不在 RTF 内；语流应在启动或空闲时预载模型并做预热，避免第一次按键才承担冷启动（[sherpa-onnx X-ASR 文档][sherpa-xasr]，2026-12-25）。该文档没有注明 CPU 型号、运行平台或功耗，只标明单线程，因此 0.036 只能作为存在可行性的证据。

可作横向警戒的是 Handy 模型页的固定测试台：AMD Ryzen 4750U、FLEURS 测试集、Q8_0、greedy。其原生流式候选 Nemotron 3.5 的普通话 CER 为 18.87%，CPU 速度 10.6×实时；同表准确率最高（CER 最低）的 Qwen3-ASR-1.7B 为 7.14% CER、CPU 2.5×实时（[Handy 普通话模型页][handy-zh]，2026-12-25）。这说明“存在中文流式选项”不等于“流式时中文足够准”。语流应把 X-ASR 与现有流式模型放在同一台目标电脑、同一份中英混说真实录音上比较，而不是跨硬件比较两个漂亮倍率。

### 4.2 whisper.cpp：可靠基线，但其 `whisper-stream` 不是原生增量状态机

whisper.cpp 是 MIT 许可的 C/C++ Whisper 推理实现，支持 CPU 与多种 GPU 后端（[README][whisper-readme]，2026-12-25）。官方把它定位为推理库，并明确称实时麦克风 `whisper-stream` 是 “naive example”：每半秒取一次音频并持续运行识别；默认参数可在源码看到 `--step 3000 --length 10000 --keep 200`（[stream README][whisper-stream-readme]、[stream.cpp][whisper-stream-cpp]，2026-12-25）。`--step 0` 会改为 VAD 滑动窗口模式，在检测到静音后转写最近 `--length` 毫秒的音频并输出块（[stream README][whisper-stream-readme]，2026-12-25）。

因此它每次是在滑动的 PCM 窗口上重新调用 `whisper_full`，不是保留声学状态后只解增量；默认输出用 ANSI 擦除行原地重写，不可直接安全地注入通用输入框（[stream README][whisper-stream-readme]，2026-12-25）。它适合作为离线文件转写、历史重识、质量对照或流式失败回退；若能满足语流实时目标，也应以完整产品管线测量，而不能把 `whisper-stream` 直接当成低延迟中文输入模块。

体积方面，whisper.cpp README 给出的原始权重磁盘/内存占用大约是：tiny 75 MiB / 273 MB、base 142 MiB / 388 MB、small 466 MiB / 852 MB、medium 1.5 GiB / 2.1 GB、large 2.9 GiB / 3.9 GB；它还支持整数 k-quant 等量化（[README][whisper-readme]，2026-12-25）。对话式键盘输入若改用 Whisper，实时体验主要取决于所选规模、滑窗是否赶得上缩短的块间隔，以及重复解码耗电。Handy 与 VoiceInk 一方面保留 Whisper 类模型，另一方面分别引入 transcribe.cpp 的流式模型和原生流式供应商；滑窗 Whisper 并非它们唯一的实时路线（[Handy 发布说明][handy-release-090]、[VoiceInk 模型注册表][voiceink-registry]，2026-12-25）。

### 4.3 本地文本修正：Qwen 小模型可做基座，但不能直接把“通用能力”当成“听写保真”

| 模型 | 规模、许可与量化文件 | 对语流的含义 |
| --- | --- | --- |
| **Qwen3.5-0.8B** | 0.8B、24 层、原生上下文 262,144、带视觉编码器的多模态因果 LM、Apache-2.0（[模型卡][qwen35]，2026-12-25）。官方 `ggml-org` GGUF 仓库存有 Q4_0 563 MB、Q8_0 834 MB；另有单独的 mmproj 视觉投影文件（[GGUF 仓库][qwen35-gguf]，2026-12-25） | VoiceInk 的本地整理模型正是基于它微调；可作中文整理的首选待测基座。官方把 0.8B 定位在原型、任务微调与研究用途，零样本清理仍需自评（[Qwen3.5-0.8B 模型卡][qwen35]、[VoiceInk Refine Mini 模型卡][voiceink-mini-hf]，2026-12-25） |
| **Qwen3-0.6B** | 0.6B 总参数、0.44B 非嵌入参数、32,768 上下文、Apache-2.0；默认开启思考模式，需要显式关闭以获得低延迟（[模型卡][qwen3]，2026-12-25）。`ggml-org` GGUF 的 Q4_0 为 429 MB、Q8_0 为 805 MB（[GGUF 仓库][qwen3-ggml]，2026-12-25）；Qwen 官方 GGUF 目前提供 Q8_0 639 MB（[官方 GGUF][qwen3-gguf]，2026-12-25） | 更小的轻量对照，适合 8 GB 级内存与较老 CPU；需要更多提示词与输出约束来控制改写和重复 |

llama.cpp 是 MIT 许可的 C/C++ 推理引擎，面向本地与云端的广泛硬件并支持多种后端；其 README 现在已经直接把 `Qwen3.5-0.8B-GGUF` 作为 CLI 与 `llama serve` 的快速开始示例（[llama.cpp README][llama-repo]，2026-12-25）。CPU 速度方面，一个对 Qwen3-0.6B Q4_K_M 的社区复现实验报告了 i7-14700HX、8 线程下 `pp512` 约 744 tok/s、`tg128` 约 73 tok/s，并称 28 线程的解码反而慢约 19%（[llama.cpp PR #34284][llama-pr]，2026-12-25；该数字来自搜索索引中的贡献者摘要，本轮未独立复测，**待核实**）。按此量级做预算推演，40 个输出 token 的生成约需 0.55 秒，尚未计 prompt 预填、模型冷启动、系统调度和其他负载；低端 CPU 可能显著更慢。

VoiceInk 已经验证了“小模型专司听写清理”的产品形态：Refine Mini 的模型卡说明它仅接受文字、用固定系统提示清理填充词、重复、口语纠错和格式，温度 0.3，并要求关闭思考；权重 4-bit、约 0.42 GB，应用要求 Apple silicon 且至少 8 GB 内存。官方也明确列出限制：会弄错大数字、名字、否定、自纠和自我修正，不能补回 ASR 漏掉的词；支持语言只有英、法、德、西、波兰语，不含中文（[VoiceInk Refine Mini 模型卡][voiceink-mini-hf]、[Refine 模型定义][voiceink-refine-model]，2026-12-25）。这同时证明了两点：本地小模型清理足以成为真实产品功能；但若没有中文训练/评测和事实保真守卫，不能直接用于语流。

还有一个实现约束：VoiceInk 的 Refine 只把固定系统提示和转写文本交给模型，不把个人词典或应用上下文交给它（[Refine 服务][voiceink-refine-service]，2026-12-25）。语流若要把专有名词和上下文交给修正模型，必须额外做提示注入防护、长度限制和术语一致性校验，不能假设模型必然会遵守。

### 4.4 延迟预算：分别测量“看见字、写完句、得到润色”

| 阶段 | 证据或决定因素 | 应记录的指标 |
| --- | --- | --- |
| 开说到首个可见字 | 至少等一个 ASR 分块，另加捕获、特征、计算、IPC、UI；样例 RTF 只覆盖计算主循环（[sherpa-onnx X-ASR 文档][sherpa-xasr]，2026-12-25） | 从热键按下到首个非空已定前缀或尾部的 p50/p95；模型冷启与已预热分开 |
| 连续更新 | 480 ms 模型分块、CPU 争用、目标应用的合成输入处理 | 部分结果更新间隔 p95、每会话漏帧数、撤销/回滚事件数、写入失败的控件类型 |
| 停顿或松键收尾 | VAD 静音阈值、preroll、tail pad、finalize；示例值不等于产品最优（[X-ASR live demo][xasr-live-demo]、[Windows README][xasr-win]，2026-12-25） | 从最后有效音节到原始最终文本的 p50/p95；断句错误率与尾字丢失率 |
| 本地修正 | 模型大小、量化、生成 token 数、CPU、并发；见 4.3 的证据与限制 | 从修正请求到可接受候选的 p50/p95；超时率、回退率、被差异预算拒绝率 |

语流产品定义把首个部分结果设为 ≤1.5 秒、更新 p95 ≤1 秒、停止后原始最终文本 ≤1.5 秒（[产品定义](00-product.md)，2026-12-25 查阅）。按 480 ms 分块与样例 RTF，识别计算本身有希望落在预算内，但输入注入、VAD 收尾和模型冷启动会吃掉余量；这些目标必须在低端目标机、麦克风实际采集和连续使用中验证。语流的“原始文本先上屏、修正异步且不通过差异预算则丢弃”的方向与行业证据一致，尤其是竞品普遍不把 LLM 放在每个 partial 上这一点（见 3.5）。

## 5. 空白、机会与风险

### 5.1 竞品做强的点与尚未解决的矛盾

- **中文流式的准确率仍是主要机会。** Handy 自己公布的普通话 FLEURS 结果中，支持原生流式的 Nemotron 3.5 为 18.87% CER、CPU 10.6×实时；表中最低 CER 的 Qwen3-ASR-1.7B 是 7.14%，但 CPU 只有 2.5×实时（[Handy 普通话模型页][handy-zh]，2026-12-25）。这不能证明 X-ASR 更准，却说明“同时要低延迟和中文高准确率”并未被现有选项轻松解决。X-ASR 的自报结果和原生双语标点支持使其值得挑战这一矛盾；需要用同一测试集、同一目标机、同一音频条件做同台评测。
- **面向中文的“开箱即用本地润色”仍弱。** VoiceInk 有成熟的本地 Refine，但明确不含中文且限 macOS（[模型卡][voiceink-mini-hf]，2026-12-25）；Handy 可用端侧 Apple Intelligence 或用户自己提供 localhost 兼容服务，本轮未见其内置面向中文听写的整理权重（[设置源码][handy-settings]，2026-12-25）；OpenSuperWhisper 内置 Qwen2.5 1.5B/7B 且限 macOS，其本地逐字实时预览只说明用于 Parakeet、25 种欧洲语言（[README][opensw-readme]，2026-12-25）。语流若能把“中文清理 + 个人词典 + 差异预算 + 失败回退”做成跨 Windows/macOS 的可验证功能，这会比单纯接一个 Qwen 更有价值。
- **原地实时写入比 HUD 预览更难，也更少见。** 本轮核实的实时上屏直接先例是 Vibe XASR 的 `type` 模式；其他主流开源听写应用主要把流式文字限制在自己的浮窗，最后再粘贴（见 2.2）。语流选择“文字在输入框里原地更新”会直接触及焦点、撤销栈、IME 和回滚安全；做好这是差异化，做不好则比稳定片段模式更容易丢字。Vibe XASR 的 Windows 说明也显示它选择了逐字符、退格回滚这条重路线；该构建自身仍标注为早期预览，说明可行性与生产稳定性之间还有验收距离（[X-ASR 仓库][xasr-repo]、[Windows README][xasr-win]，2026-12-25）。
- **许可与可审计性是语流可以占据的位置。** 主流应用中 VoiceInk 是 GPL-3.0，其余可直接借鉴的 Handy、OpenSuperWhisper、OpenWhispr 为 MIT；模型又有 Apache-2.0、OpenMDW-1.1、自定义许可等不同条款。如果语流保持应用 MIT、模型独立分发和清晰的评测/校验和，它在可嵌入、可再分发和可审计方面比 GPL 项目更容易被采用；前提是不要把 GPL 代码或限制性权重混入 MIT 树（[VoiceInk LICENSE][voiceink-license]、[Handy 许可证][handy-license]、[X-ASR 许可证][xasr-license]，2026-12-25）。

### 5.2 风险与待核实项

| 项目 | 风险 | 最小验证 |
| --- | --- | --- |
| X-ASR 真实质量 | 现有 CER/WER 为作者自报，公开页数值还互相不一致；无独立中文混说测试；技术报告未发布（[X-ASR README][xasr-repo]、[HF 模型卡][xasr-hf]，2026-12-25） | 固定权重版本；用自录中英混说、不同口音/噪声/语速测试；与离线 X-ASR、Handy 的 Nemotron 同台；记录 CER、标点、插入/删除、实体保真 |
| CPU/时延外推 | RTF 样例无 CPU 型号且不含模型创建、VAD、注入或等待目标窗口；语流目标机可能是低端 4 核 CPU（[sherpa-onnx X-ASR 文档][sherpa-xasr]，2026-12-25） | 在目标 Windows/macOS 机测首字 p95、更新间隔 p95、最后音节到原始/润色文本 p95、CPU 占用、内存和温度/降频；分别测 int8 480/960 ms、fp32 |
| 第一方 Vibe XASR | Windows README 自己标注早期预览；默认 960 ms，流式打字依赖回格，生产稳定性未被本轮实测（[X-ASR 仓库][xasr-repo]、[Windows README][xasr-win]，2026-12-25） | 在记事本、Chromium/Electron 编辑器、VS Code、终端、Office/常见中文 IME 中逐项验证；检查撤销栈与用户手动输入竞争；代码/产物许可范围另核 |
| 本地 LLM 保真 | VoiceInk 模型卡已指出数字、姓名、否定和自纠出错；中文没有本地 Refine 的公开效果；小模型可能重复或扩写（[VoiceInk Refine Mini 模型卡][voiceink-mini-hf]，2026-12-25） | 建中文听写修正集；测实体/数字/否定保持率、增删字比例、相似度、格式；按会话文本保存原文；差异预算超限或超时必须拒收；0.6B/0.8B、思考关闭、不同量化都测 |
| 光标与写入兼容 | 常见应用不暴露可靠 caret，终端/浏览器/Electron 行为不同；合成输入可能触发自动补全、输入法或快捷键；查询 AX 卡住会阻塞 UI（[OpenSuperWhisper FocusUtils][opensw-focus]、[Handy README][handy-readme]，2026-12-25） | 做 caret→鼠标→固定位置三级回退；全局热键线程不等待 AX；测试非激活/点击穿透；把直接实写限制在可编辑焦点且可冻结的会话；提供稳定片段模式 |
| 许可边界 | Handy MIT 不等于其所有模型可无条件使用；其流式候选 Nemotron 在模型页标 OpenMDW-1.1；VoiceInk 是 GPL-3.0，Refine V1 为自定义许可；Vibe XASR 应用目录没在所见 README 中单独说明许可（[Handy 模型页][handy-nemotron]、[VoiceInk LICENSE][voiceink-license]、[Refine V1 模型卡][voiceink-v1-hf]、[X-ASR 许可证][xasr-license]，2026-12-25） | 每个运行时、模型权重、字体/图标和应用复制来源分别记录 SPDX、NOTICE 与再分发条件；不复制 GPL 源码；模型不随 MIT 源码仓直接分发；法律结论需专业复核 |
| 官方文档漂移 | Handy 官网 FAQ 仍写“实时转写尚未支持、是计划功能”，但 0.9.0 发布说明和当前源码已经实现原生流式预览（[FAQ][handy-faq]、[0.9.0 发布说明][handy-release-090]，2026-12-25）；OpenWhispr 听写是否实时预览本轮未核实 | 以所安装版本的发布说明/源码行为为准做验收；对 OpenWhispr 下载版本或源码核实其局部预览能力，不引用陈旧 FAQ 作竞争结论 |

### 5.3 建议的技术路线

1. **ASR 主路径**：X-ASR-zh-en 480 ms、punct、int8，经 sherpa-onnx 的在线识别接入；保留 960 ms 作为可切档，离线 X-ASR 作为高质量重识别或失败回退。应用层计算已定前缀与尾部，别把引擎每次返回的整体字符串直接当成最终文本。首版的验收应先跑同机中文混说基准，再决定是否把 480 ms 设为默认。
2. **采集与终点**：16 kHz 单声道采集；VAD 负责句中端点，松键负责立即结束；加 onset preroll 与不短于分块的尾垫；去掉 CJK 间多余空格；在松键后必须等待最终化完成再冻结会话。
3. **交互**：以不抢焦点的光标旁状态标记为第一优先；能读 caret 就近，读不到就回退鼠标/屏幕边角；实时写入采用差异回滚并附带稳定片段回退，绝不能修改会话外文字或用户手动输入。
4. **本地修正**：先做无需模型的规则清理和词典；再验证 Qwen3.5-0.8B（Q4_0/Q8_0，优先）与 Qwen3-0.6B（Q4_0，轻量对照）。关闭思考；设置短输入/短输出、单并发、超时、过期结果丢弃和事实保真校验；默认先上原始文本，候选不通过预算就保留原文。

## 6. 参考链接

以下均为本报告使用的首要来源，访问日期均为 2026-12-25。具体到源码文件或更细证据的链接在各节内给出。

**应用与产品**

- [Handy README](https://github.com/cjpais/Handy#readme)、[0.9.0 发布说明](https://github.com/cjpais/Handy/blob/main/src/content/release-notes/0.9.0.md)、[MIT LICENSE](https://github.com/cjpais/Handy/blob/main/LICENSE)、[Handy 普通话模型基准](https://models.handy.computer/languages/zh/)、[Handy FAQ（已滞后）](https://handy.computer/docs/faq)
- [VoiceInk README](https://github.com/Beingpax/VoiceInk#readme)、[GPL-3.0 LICENSE](https://github.com/Beingpax/VoiceInk/blob/main/LICENSE)、[Refine Mini 模型卡](https://huggingface.co/beingpax/VoiceInk-Refine-Mini)、[Refine V1 模型卡](https://huggingface.co/beingpax/VoiceInk-Refine-V1)
- [OpenSuperWhisper README](https://github.com/my-monkeys/OpenSuperWhisper#readme)、[OpenWhispr README](https://github.com/OpenWhispr/openwhispr#readme)

**ASR 引擎、模型与部署**

- [X-ASR GitHub](https://github.com/Gilgamesh-J/X-ASR)、[X-ASR-zh-en 模型卡](https://huggingface.co/GilgameshWind/X-ASR-zh-en)、[Apache-2.0 LICENSE](https://github.com/Gilgamesh-J/X-ASR/blob/main/LICENSE)、[本地 live demo](https://github.com/Gilgamesh-J/X-ASR/blob/main/X-ASR-zh-en/deployment/x-asr-live-demo/README.md)、[Vibe XASR Windows 说明](https://github.com/Gilgamesh-J/X-ASR/blob/main/projects/Vibe_XASR/windows_build/README.md)
- [sherpa-onnx GitHub](https://github.com/k2-fsa/sherpa-onnx)、[X-ASR 官方文档（含 RTF 与体积样例）](https://k2-fsa.github.io/sherpa/onnx/x-asr/index.html)、[标点模型文档](https://k2-fsa.github.io/sherpa/onnx/punctuation/pretrained_models.html)
- [whisper.cpp README](https://github.com/ggml-org/whisper.cpp#readme)、[stream 示例说明](https://github.com/ggml-org/whisper.cpp/blob/master/examples/stream/README.md)、[stream 源码](https://github.com/ggml-org/whisper.cpp/blob/master/examples/stream/stream.cpp)

**本地 LLM 与文本修正**

- [Qwen3.5-0.8B 模型卡](https://huggingface.co/Qwen/Qwen3.5-0.8B)、[ggml-org Qwen3.5-0.8B-GGUF](https://huggingface.co/ggml-org/Qwen3.5-0.8B-GGUF)
- [Qwen3-0.6B 模型卡](https://huggingface.co/Qwen/Qwen3-0.6B)、[Qwen 官方 Qwen3-0.6B-GGUF](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF)、[ggml-org Qwen3-0.6B-GGUF](https://huggingface.co/ggml-org/Qwen3-0.6B-GGUF)
- [llama.cpp README](https://github.com/ggml-org/llama.cpp#readme)、[Qwen3-0.6B CPU 基准讨论 PR #34284（数字待复核）](https://github.com/ggml-org/llama.cpp/pull/34284)

[handy-readme]: https://github.com/cjpais/Handy#readme
[handy-release-090]: https://github.com/cjpais/Handy/blob/main/src/content/release-notes/0.9.0.md
[handy-license]: https://github.com/cjpais/Handy/blob/main/LICENSE
[handy-cargo]: https://github.com/cjpais/Handy/blob/main/src-tauri/Cargo.toml
[handy-policy]: https://github.com/cjpais/Handy/blob/main/src-tauri/src/managers/transcription/policy.rs
[handy-live]: https://github.com/cjpais/Handy/blob/main/src-tauri/src/managers/transcription/live.rs
[handy-transcription]: https://github.com/cjpais/Handy/blob/main/src-tauri/src/managers/transcription.rs
[handy-overlay]: https://github.com/cjpais/Handy/blob/main/src-tauri/src/overlay.rs
[handy-overlay-ui]: https://github.com/cjpais/Handy/blob/main/src/overlay/RecordingOverlay.tsx
[handy-settings]: https://github.com/cjpais/Handy/blob/main/src-tauri/src/settings.rs
[handy-actions]: https://github.com/cjpais/Handy/blob/main/src-tauri/src/actions.rs
[handy-faq]: https://handy.computer/docs/faq
[handy-zh]: https://models.handy.computer/languages/zh/
[handy-nemotron]: https://models.handy.computer/models/nemotron-3.5-asr-streaming-0.6b/
[voiceink-readme]: https://github.com/Beingpax/VoiceInk#readme
[voiceink-license]: https://github.com/Beingpax/VoiceInk/blob/main/LICENSE
[voiceink-registry]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Features/ModelLibrary/Models/TranscriptionModelRegistry.swift
[voiceink-realtime]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Features/ModelLibrary/Models/TranscriptionRealtimeSupport.swift
[voiceink-stream]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Features/Recording/Streaming/StreamingTranscriptionService.swift
[voiceink-notch]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Features/Recording/Views/NotchRecorderView.swift
[voiceink-mini]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Features/Recording/Views/MiniRecorderView.swift
[voiceink-refine-model]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Features/ModelLibrary/Models/VoiceInkRefineModel.swift
[voiceink-refine-service]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Features/ModelLibrary/State/VoiceInkRefineService.swift
[voiceink-ollama]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Infrastructure/Providers/Enhancement/Ollama/OllamaService.swift
[voiceink-timeout]: https://github.com/Beingpax/VoiceInk/blob/83c3e45cfc01fbdca742efaed2d99020a5b12265/VoiceInk/Infrastructure/Providers/Enhancement/EnhancementRequestSettings.swift
[voiceink-mini-hf]: https://huggingface.co/beingpax/VoiceInk-Refine-Mini
[voiceink-v1-hf]: https://huggingface.co/beingpax/VoiceInk-Refine-V1
[opensw-readme]: https://github.com/my-monkeys/OpenSuperWhisper#readme
[opensw-focus]: https://github.com/my-monkeys/OpenSuperWhisper/blob/master/OpenSuperWhisper/Utils/FocusUtils.swift
[opensw-indicator]: https://github.com/my-monkeys/OpenSuperWhisper/blob/master/OpenSuperWhisper/Indicator/IndicatorWindowManager.swift
[openwhispr]: https://github.com/OpenWhispr/openwhispr#readme
[xasr-repo]: https://github.com/Gilgamesh-J/X-ASR
[xasr-hf]: https://huggingface.co/GilgameshWind/X-ASR-zh-en
[xasr-license]: https://github.com/Gilgamesh-J/X-ASR/blob/main/LICENSE
[xasr-deploy]: https://github.com/Gilgamesh-J/X-ASR/blob/main/X-ASR-zh-en/deployment/README.md
[xasr-live-demo]: https://github.com/Gilgamesh-J/X-ASR/blob/main/X-ASR-zh-en/deployment/x-asr-live-demo/README.md
[xasr-win]: https://github.com/Gilgamesh-J/X-ASR/blob/main/projects/Vibe_XASR/windows_build/README.md
[sherpa-repo]: https://github.com/k2-fsa/sherpa-onnx
[sherpa-xasr]: https://k2-fsa.github.io/sherpa/onnx/x-asr/index.html
[sherpa-punct]: https://k2-fsa.github.io/sherpa/onnx/punctuation/pretrained_models.html
[whisper-readme]: https://github.com/ggml-org/whisper.cpp#readme
[whisper-stream-readme]: https://github.com/ggml-org/whisper.cpp/blob/master/examples/stream/README.md
[whisper-stream-cpp]: https://github.com/ggml-org/whisper.cpp/blob/master/examples/stream/stream.cpp
[qwen35]: https://huggingface.co/Qwen/Qwen3.5-0.8B
[qwen35-gguf]: https://huggingface.co/ggml-org/Qwen3.5-0.8B-GGUF
[qwen3]: https://huggingface.co/Qwen/Qwen3-0.6B
[qwen3-gguf]: https://huggingface.co/Qwen/Qwen3-0.6B-GGUF
[qwen3-ggml]: https://huggingface.co/ggml-org/Qwen3-0.6B-GGUF
[llama-repo]: https://github.com/ggml-org/llama.cpp#readme
[llama-pr]: https://github.com/ggml-org/llama.cpp/pull/34284
