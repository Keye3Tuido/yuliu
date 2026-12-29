# 语流架构与安全边界

本文描述 v0.3.0 的实际实现。产品约定见 [产品定义](00-product.md)，证据与选型见 [先行调研](01-research.md)，模型/fork 决策见 [ADR 0002](adr/0002-fork-and-model-strategy.md)，2026-12-26 的模型复评与提示调整见 [ADR 0003](adr/0003-model-upgrade-recheck.md)。

## 1. 一页总览

```
全局快捷键 (pynput) ──┐
托盘 / 模型安装任务 ──┼──> DictationController（Qt 主线程，状态机）
麦克风 PortAudio 回调 ─> 100 ms float32 队列 ─> AsrWorker 线程
                                           │ X-ASR 流式 + SenseVoiceSmall 分段
                                           ▼
                           TranscriptState（已定前缀 / 尾部 / 修订映射）
                              │ 原文立刻显示            │ 按稳定段修正
                              ▼                        ▼
                    compute_edit 最小差异      LocalChatCorrector（线程池）
                              │                        │ HTTP 127.0.0.1
                              ▼                        ▼
                  Windows InputAdapter        llama-server 子进程（随机端口 + 随机 API key）
                  SendInput / UIAutomation         Qwen GGUF，仅本机回环
                              │
                              ▼
                     当前可编辑输入框 + 光标旁 FloatingOverlay
```

- 主线程只做状态机、输入注入和界面更新。
- PortAudio 回调只拷贝 16 kHz 单声道 float32 音频、更新电平并放入 `queue.Queue`；不做推理或绘图。
- `AsrWorker` 独占一个 `OnlineStream`，每次 `accept_waveform` 后尽可能 `decode_stream`，发生变化就发出部分结果；停止时先读完队列，再分 15 步补 1.5 秒尾静音、边解码边发出新增的部分结果，最后 `input_finished()` 并发最终结果。
- 修正在线程池中执行；`llama-server` 是独立子进程。修正永远不阻塞识别或原始文字上屏。
- 悬浮胶囊是独立顶层窗口：`Tool | FramelessWindowHint | WindowStaysOnTopHint | WindowTransparentForInput | WindowDoesNotAcceptFocus`，并设置 `WA_ShowWithoutActivating` 与 `WA_TransparentForMouseEvents`，不抢焦点、可点击穿透。
- 设备列表刷新：`AudioDeviceMonitor`（`device_monitor.py`）订阅 `QMediaDevices.audioInputsChanged`（Windows/macOS 的 OS 设备变更通知），400 ms 去抖后通知应用重扫。`refresh_input_devices()` 只在没有打开的采集流时重启 PortAudio 以看到新设备（CoreAudio 尤其需要）；录音中（listening / finalizing）的刷新请求挂起，控制器回到 `idle` 后执行。设备列表和当前选择都未变化时不重建设置页下拉框。QtMultimedia 不可用或未发出通知时，保留手动“刷新设备”与启动/采集失败时的重扫。

## 2. 会话状态机

```
            触发且门禁通过
    idle ───────────────────────> listening
      ▲                              │ 停止触发（切换 / 松开长按键）
      │                              ▼
      ├──────────── 完成 ───────── finalizing（等最终 ASR、修正预算）
      │
      └──── 焦点改变 / 用户键鼠 / 写入失败 / 改写超预算 ────> idle
```

实现位于 `src/yuliu/controller.py`，状态有 `idle`、`listening`、`finalizing`。启动门禁依次为：

1. 本地 ASR 模型已载入并预热；
2. `device_available()` 确认所选设备有输入通道（真正打开失败也会拒绝开始）；
3. 平台输入权限正常；
4. `get_caret()` 返回当前系统焦点且不是密码框；不要求焦点处是文本控件，也不按控件类型、只读标记、可写性或选区接口否决。系统有焦点就进入聆听。

全部通过才打开麦克风、创建流并进入 `listening`。同一时刻只允许一个会话。焦点处没有可回改的选区时，按稳定识别前缀持续流式追加到当前焦点，不回删已有文字。`request_toggle()` 在聆听中请求停止、在收尾中只提示正在完成（不提前冻结或丢弃）、在空闲时尝试开始；`request_hold_stop()` 只结束长按启动的会话。停止不依赖焦点是否仍在输入框。

以下事件停止改写当前段或切分片段，听写会话本身继续（只有用户停止或应用退出才结束并收尾，不再因为焦点暂时不可用而提前结束）：

- `still_same()` 失效、焦点变化、完全没有焦点或变为密码框：冻结旧段写入，继续聆听；焦点恢复或切到新位置后，从新段继续流式输出。密码/安全框期间不写；
- 会话中出现不属于停止快捷键前缀的普通按键、鼠标点击（`HotkeyManager.user_activity`）：切断旧段回改；
- 合成退格/文字失败，或写入前发现焦点改变：停止该次写入，保留会话；
- 单次差异需要回退超过 80 个字符：聆听中开启新段，收尾中冻结输入框写入，防止失控删除。

## 3. 识别、稳定前缀与修订

### 3.1 流式识别

- 模型为 X-ASR-zh-en 480 ms 流式 Zipformer transducer，int8 encoder/joiner，自带标点与英文大小写，中英混说，Apache-2.0。由 `sherpa_onnx.OnlineRecognizer.from_transducer` 加载，`model_type="zipformer2"`，greedy 解码，端点检测关闭。
- `asr_mode` 缺省为 `dual`。`sensevoice` 单开按已解码的语音段输出，`default` 单开沿用 X-ASR 实时识别。双开时五语分支按静音分段，最长 20 秒，最多三片在途；复核超时或解码失败保留实时结果。仅低风险标点差异可交本机 Qwen 交换顺序判断，双开或五语单开均可处理稳定片段。
- 音频来自 `sounddevice.InputStream`：优先 16 kHz、单声道、float32、100 ms 块；设备拒绝 16 kHz 时用其原生采样率并在回调里线性重采样到 16 kHz。
- 部分结果：worker 在识别文本变化时发出 `AsrEvent`，经 `_AsrBridge` 的 Qt 信号排队到主线程；当前完整结果成为 `raw`。
- 最终结果：停止时先关闭音频流，然后把哨兵对象排在音频队列已有块之后；worker 处理完队列，再按 100 ms 步进补 1.5 秒尾静音（`FINAL_DRAIN_SECONDS`），每步尽量解码，有新文本就作为部分结果发出，最后 `input_finished()` 并发出 `final=True`。如果 4.0 秒内没有 final，控制器才把当前 raw 当作最终文本继续收尾。收尾期间重复按切换键不再强制跳过；若继续输入、点击或焦点离开，控制器只停止向目标输入框写入，不会中止收尾，已排队/在途的最终修正继续完成并更新预览。
- 不用 VAD/自动端点判定“用户说完”；用户通过切换键或松开长按键明确结束。
- 模型加载与预热（解码 0.25 秒静音）在后台任务中完成，避免第一次热键才加载。

### 3.2 已定前缀与尾部

`TranscriptState`（`src/yuliu/transcript.py`）保存：

| 字段 | 含义 |
| --- | --- |
| raw | ASR 当前整段结果，可能修订尾部 |
| stable_len | raw[:stable_len] 已稳定到可以交给模型 |
| corrected_len / corrected | 已处理的 raw 前缀及其显示文本（含模型修正） |
| in_flight | 当前唯一的模型请求，带 id、generation 与 raw 范围 |

稳定规则：每个前缀独立等待 `stable_hold_ms`（默认 180 ms），不因持续追加而重置。ASR 修订已处理内容时按原文和结果的双偏移检查点回滚，仅保留公共前缀内的完整段；丢弃受影响的旧请求。

### 3.3 快路径与模型路径

- 快路径 `normalize_fragment()` 立即运行，只做确定性排版：去掉汉字之间和中文标点后的空格；清理句首/停顿处“嗯/呃/额”等填充词；合并有限的常见重复词（我们、这个、就是、我我…）；合并重复标点。它不猜同音字、不改写措辞。
- 每次请求最多 64 个原文字符，优先按标点切分，超长不可拆分的标识符原样保留。普通纠错到达字数阈值或短暂停顿后提交，翻译优先等整句，连续长句留出尾部。停止后逐段处理剩余文本。不同模式分别使用纠错、整理、翻译提示词，不发送前文。

桌面端普通听写固定使用初版简短校对提示词和原始单样本请求，不发送静态 few-shot 示例、整理或翻译要求。模型及提示词配置已移除，旧配置在启动时清零；只保留快捷键、麦克风、自启等非模型偏好。
- 同一时刻只有一次模型请求。返回后由 `TranscriptState.accept_correction()` 校验 id、generation、范围、原文；过期或原文已变化的请求无操作。
- 每段单独计时，普通实时纠错默认 2.2 秒，整理、翻译和收尾默认 4.5 秒；失败段保留原文。
- 模型/服务不可用连续两次后，本会话停用模型路径，转为只做快路径。

### 3.4 修正守卫

模型经本地 OpenAI 兼容 `/v1/chat/completions` 调用，`temperature=0`，要求只返回改后的片段。响应必须通过 `correction_allowed(raw_fragment, candidate)`：

- 非空、无换行/制表符；长度不能异常扩张（≤ 原长 ×1.6 + 8）或收缩（> 原长 ×0.4 + 4）；
- 不得减少 ASCII 英文或数字单词数量，禁止把 `hello world` 改成 `helloworld`、`we are` 改成 `weared`；
- 不含“作为 AI / 抱歉 / 无法完成 / 以下是修正”等助手解释；
- 与原文 `SequenceMatcher` 相似度 ≥ 0.62；
- 改动字符数（opcodes 累计）不超过 `max(3, min(32, ceil(len(raw)*0.34)+1))`；
- 输出清洗只剥离 Markdown 围栏、常见“修正后：”前缀、成对引号和换行。

这组门槛是保守产品策略，不是语法正确的证明；宁可漏改，也不让模型乱改。

## 4. 原地写入：所有权、差异与平台适配

### 4.1 会话所有权

`_inserted` 只记录当前可回改段。聆听期间焦点在哪就写到哪里：键鼠操作、光标移动或焦点切换到另一个位置时只切断旧段回改，后续识别结果写入新焦点；旧位置已经写出的文字留在原处，不迁移到新焦点。切段冻结旧预览、隔离异步修正，累计识别结果扣除旧段前缀后再写入；跨段前缀发生改写时不重放不确定的文本。没有可用选区时按稳定识别前缀或已接受的本地修正片段持续流式追加，不回删已有文字。

桌面在等待最终识别时继续推进稳定片段。基础纠错共用从最终识别到达时起算的收尾预算（常规和终稿超时取较小值），不截断 ASR 尾音；预算耗尽保留未修正原文。翻译和整理仍分段处理。基础纠错在停止后合并中间写入，只在完成时更新一次目标。日志按毫秒记录停止到识别终稿、终稿到最后一次提交前、收尾注入用时，不写正文。安卓普通纠错的全部剩余片段共用 2.2 秒，超时保留原文，翻译和整理仍逐段完成。

桌面和安卓只在本次识别流内复用成功片段，分别限制为 64、256 条。桌面还匹配上下文和请求阶段；安卓模型每段独立推理。已复用的内容仍按当前接缝处理标点和空格。

安卓流式纠正在终稿只改动标点或空格时按非标点内容对齐，保留已整理的完整前缀，只发送新增尾段；同一会话中未变化且未超过 256 条缓存的分片直接复用。真正的字词改动仍从首个受影响分片起回退，后续上下文可能需重算。拼接时折叠连续重复的中文标点，去掉句末后多余的逗号，并用句号等替换悬空的逗号，避免逐段整理后出现标点叠加。

焦点处存在选中文字时不专门跟踪、替换或回删选区：控制器把这种焦点当作追加目标，按普通输入向当前焦点流式写入，是否覆盖选区由目标应用决定。其余可定位输入框每次修订前核对控件身份与折叠选区，逐次退格后和文字注入后复核位置。`compute_edit` 只规划本段后缀；位置不符时停止本次写入，不尝试额外撤回。 macOS 写入后若同一控件仍报告写入前的折叠位置，最多用 60 毫秒重读，不重发按键或文本。Windows 写入或收尾确认时 UIA 若仍返回写入前的旧光标，同样最多用 60 毫秒只读重读，不重发内容；实际位置改变仍停止写入。同一输入框在选区暂时不可写、恢复后光标仍在原预期位置时，保留英文词间空格并同步写入实际文本；跨输入框的英文预览保留识别分隔空格，新框不补前导空格。 录音中 Mac 写入未确认时，不立即把未写入的词计入旧段。后续快照若确认达到预期位置则续写；若同一控件的选区和可读字符数均保持原值且无人工操作，则从已确认前缀重新计算一次差异。

不读取原文或剪贴板，也不专门改写已有选区；焦点处有选区时只发送普通输入，由目标应用按键盘语义处理选区。会话结束/中止后 `_frozen=True`，不再写入；迟到的 worker 结果因 generation 不匹配被忽略。

边界：只检查位置和焦点，不读取正文，因此不能识别保持相同选区的等长替换，原生按键注入与其他应用的修改也不是原子操作。Windows 原生 Edit/RichEdit 使用限时 EM_GETSEL，macOS 使用 AXSelectedTextRange 或唯一的 AXSelectedTextRanges。单光标 UIA 控件在范围副本上测量 Character 单位，按本次写入长度核对；无法计数时逐字确认前进，退格后须回到上一端点。没有范围接口时按稳定片段持续流式追加，不能排除隐藏的选区，也从不回删。Windows 以前台窗口作为键盘输入目标，优先使用其聚焦子控件；没有子控件焦点时直接把前台窗口当作焦点，不按控件类型、UIA 可写/只读标志或选区接口拒绝。有焦点且非密码时，UIA 只用于定位和尝试就地修订；UIA 失败、选区异常、无选区或读不到控件时退化为向当前焦点流式追加，不回删已有文字。macOS 同样只要有焦点且非安全框就接受；AX 无法识别焦点元素时向当前最前台应用流式追加。会话中出现的非折叠选区同样按追加目标处理：仍向该焦点流式输入，由目标应用按普通打字决定是否替换选区，语流不跟踪或回删选区内容。收尾时 `_writes_blocked` 冻结输入框，主窗口“上次听写”仍更新，允许手动复制。

### 4.2 Windows

- 全局快捷键由 `src/yuliu/system/windows_hotkeys.py` 的独立消息线程经 `RegisterHotKey` 注册与分发，不依赖管理员进程的低级键盘钩子。切换键含 `MOD_NOREPEAT`，每次物理按下只产生一个 `WM_HOTKEY`；长按 `F8` 保留系统自动重复，普通窗口通过定时读取 `GetAsyncKeyState` 和 pynput 的 key-up 快速结束，若 UIPI 隐藏键状态，则用自动重复作为“仍按住”的心跳，静默超过系统重复延迟加余量即判定松开。pynput 继续负责键盘/鼠标活动信号和原生注册失败时的回退；原生可用时不再重复发出切换/长按动作。设置页录入快捷键期间会暂停系统注册，保存或取消后再注册，避免系统抢先消费录入按键。原生注册失败会发出提示并退回 pynput 监听。
- 前台窗口、线程焦点与 caret 句柄由 `GetForegroundWindow` / `GetGUIThreadInfo` 快速获取，用于每 80 ms 的 `still_same()` 廉价校验。
- 启动前和约每 320 ms 用系统 `GetForegroundWindow` / `GetGUIThreadInfo.hwndFocus` 确认当前焦点；UIA 只用于定位、密码检查并尝试精确定位。控件类型、只读标志或选区读取失败不阻止开始，转为向当前焦点流式追加。
- Caret 位置来自 UIA TextPattern 选中范围的最后一组边界矩形；取不到时退回控件外接矩形附近。UIA/Win32 返回物理屏幕像素，`overlay.physical_to_qt()` 用当前显示器矩形与 Qt 逻辑 geometry/devicePixelRatio 映射到逻辑坐标（本机 3840×2160 物理 / 1920×1080 逻辑、DPR 2）。
- Windows 在标准 Unicode Edit / RichEdit 折叠选区使用 `EM_REPLACESEL` 直接插入；其他编辑器使用 `KEYEVENTF_UNICODE`。退格仍逐次验证，写入结果不明时不重试。

### 4.3 macOS

实现位于 `src/yuliu/system/macos.py`；测试机是 Windows，因此标记为“已实现，未做真机验收”。

- 用 ApplicationServices Accessibility：`AXIsProcessTrusted` 检查权限，`AXUIElementCreateSystemWide` 取 AXFocusedUIElement，接受 AXTextField / AXTextArea / AXSearchField / AXComboBox，拒绝 AXSecureTextField，并尽可能检查 AXValue 是否可设置。
- macOS 光标矩形须有效且落在编辑框附近。优先 AXBoundsForRange；它为无效零矩形时查询 AXBoundsForTextMarkerRange，随后才使用相邻字符、输入框边缘或鼠标。
- macOS 所有可编辑控件通过 Quartz CGEvent 提交 Unicode 文本，不按应用名分流，不使用 AXSelectedText 写入或剪贴板。AX 的“可写”属性只用于确认当前位置允许输入，不能证明 Electron 编辑器真正写入。
- 需要辅助功能权限；打包 Info.plist 必须包含 NSMicrophoneUsageDescription。
- 自动安装运行时目标为 macOS 13+ Apple Silicon（llama.cpp b13710）；Intel Mac 首版通过模型页的“服务地址”使用智能修正。ASR 受 sherpa-onnx 对应平台 wheel 可用性约束。

### 4.4 悬浮状态胶囊

`src/yuliu/overlay.py` 的 FloatingOverlay 是独立无边框顶层窗口，固定 **164×38 逻辑像素**（v0.2 迷你化，较之前 236×56 面积约减半）；Orb 半径 11、12 px 粗体文字、圆角随高度；优先放在光标右下（放不下则上翻/左移并按屏幕可用边界裁剪）。拒绝原因使用短句，并在绘制时做省略保护，避免文字越出迷你胶囊。状态：

| 状态 | 触发 | 绘制 |
| --- | --- | --- |
| listening | 进入 listening | 青紫渐变 orb，受 12.5 Hz 电平驱动的四柱与脉冲外环 |
| finalizing | 进入 finalizing | 旋转弧 + 呼吸中心点 |
| rejected | 门禁失败 | 2 秒红色提示，不打开麦克风 |
| 已修正闪光 | 模型修改被接受 | 右上角短暂星芒，不打断聆听 |

动画定时器 33 ms，仅显示时运行；失焦/中止时隐藏。`WA_ShowWithoutActivating`、WindowTransparentForInput、WA_TransparentForMouseEvents 让胶囊不成为输入目标。电平、caret 锚点、状态与 rejected 都通过 Qt 信号连接。

## 5. 模型、运行时与离线边界

| 组件 | 默认 | 来源 / 校验 | 大小 | 许可 |
| --- | --- | --- | --- | --- |
| ASR | X-ASR 480 ms int8 punct | 4 个文件，SHA-256 固定在 models.py；优先 hf-mirror.com，回退 huggingface.co | ≈161.4 MB | Apache-2.0 |
| 五语 ASR | SenseVoiceSmall INT8 | 2024-07-17 原版模型与词表 | ≈228 MiB | FunASR Model License v1.1 |
| LLM | Qwen3.5 0.8B Instruct GGUF（以 models.py 为准） | GGUF 单文件，SHA-256 固定 | 约 553 MB | Apache-2.0 |
| 运行时 | llama.cpp b13710 | 官方 release 压缩包，SHA-256 固定；Windows x64 与 macOS arm64 | 26.5 / 17.1 MB | MIT |

Git 不存权重。打包脚本按固定长度及 SHA-256 校验七个模型文件和运行时归档。桌面启动在后台验证缓存，仅缺失或损坏时从随包资源原子恢复。源码环境可单独下载。

运行时隔离：

- llama-server 只绑定 127.0.0.1 的随机空闲端口，每次启动生成随机 24 字节 API key；没有 Bearer 的请求不能调用模型；CORS 限制为 localhost；关闭 Web UI 与日志。
- 本地听写不依赖外网。正式版自动更新可在设置中关闭。旧服务卡不参与识别与修正。
- 无遥测、账号或崩溃上报。
- 日志写 `<home>/logs/yuliu.log`（1 MB × 3 滚动），只含状态、任务键、耗时和错误类型，不含 raw/display/candidate 等转写正文；session_finished 摘要移除 text。
- 配置只保存快捷键、麦克风索引、修正偏好、模型来源/下载 URL 与服务 URL；API key 只从环境变量读取，不保存；不保存录音、转写历史。
- 主输入通道不使用剪贴板。

## 6. 模块地图

| 模块 | 职责 |
| --- | --- |
| __main__.py | 桌面入口；--diagnose、--list-devices、--transcribe、--benchmark |
| app.py | 组装窗口/托盘/控制器；后台任务、模型生命周期、权限轮询 |
| main_window.py | 首页、模型与修正、设置三页窗口；状态与表单校验 |
| overlay.py | 光标旁状态胶囊、动态绘制与高 DPI 定位 |
| visuals.py / theme.py | 矢量 orb、配色与样式表 |
| controller.py | 会话状态机、门禁、焦点校验、异步修正调度与上屏 |
| transcript.py | 稳定前缀、修正映射、修正守卫 |
| editing.py | 最小差异与最大退格上限 |
| asr.py / audio.py | 流式识别 worker、WAV 工具与麦克风采集 |
| correction.py / local_llm.py | 本地模型请求、响应守卫、运行时下载、llama-server 管理 |
| models.py | 模型目录、固定哈希、Range 下载器与校验 |
| system/ | Windows UIA+SendInput+RegisterHotKey 全局热键、macOS AX+pynput、空实现与 CaretInfo |
| hotkeys.py | 切换连击与长按状态机、注入事件抑制、键鼠活动信号 |
| config.py / paths.py | 配置与数据/模型目录解析 |
| diagnostics.py | 只读诊断（无正文） |

## 7. 数据目录与启动参数

- 默认 home：Windows `%APPDATA%\Yuliu`，macOS `~/Library/Application Support/Yuliu`，Linux `$XDG_DATA_HOME/Yuliu`。
- 模型目录：`$YULIU_MODELS_DIR` > 源码仓库 `models/`（存在时）> `<home>/models`；打包后用 `<home>/models`。
- `YULIU_HOME` 覆盖 home（隔离测试）；`YULIU_DISABLE_HOTKEYS=1`、`YULIU_DISABLE_TRAY=1` 用于无交互冒烟；`YULIU_LLAMA_SERVER` 可指向 llama-server。
- 配置 `<home>/config.json`（原子替换）；日志 `<home>/logs/yuliu.log`。
- 有系统托盘且 `continue_in_background=true`（默认）时，关闭主窗口隐藏到托盘；取消勾选后关闭窗口会退出。彻底退出用托盘菜单；退出时停止 llama-server、热键、控制器与定时器。
- 桌面应用按数据目录持有进程锁，重复启动只通知已有窗口；后台自启不抢前台。macOS 另接收 Finder 重开事件。命令行诊断与离线转写独立运行。

## 8. 取舍与尚未覆盖

- 不做历史存储或撤销整段；只有内存中的“上次听写”预览和复制。撤销由目标应用承担，且逐字符/退格会打断其撤销栈。
- 焦点在哪就写到哪里：Windows 以前台窗口（优先其聚焦子控件）为目标，macOS 以当前前台焦点为目标；焦点处有没有输入框、是不是只读、有没有选区接口都不阻止输出。没有可用选区时流式追加稳定片段，不回删已有文字。只有完全没有焦点、输入权限不可用或焦点是密码/安全框时不写；提权窗口受 UIPI 限制，游戏/远程桌面未覆盖。
- 麦克风接入或移除会自动刷新设备列表，但不会把进行中的录音无缝迁移到另一只麦克风；没有领域热词、个人词典 UI、翻译或格式化。
- macOS 仍需真机验收：见 [macOS 验收清单](04-macos-checklist.md)。
- Windows 真实输入验证覆盖了 WinUI Notepad、真实 SendInput Unicode 与退格；浏览器和 Electron 的实际输入兼容性仍需逐应用确认。

## 9. 启动、后台与开机自启（v0.2）

- **启动入口**：`Yuliu.cmd` 双击后确保 `.venv` 与依赖存在，再用 `pythonw.exe -m yuliu` 启动（传 `--background` 可只驻留托盘）；`Yuliu.command` 是 macOS 的等价脚本。`YULIU_LAUNCHER_CONSOLE=1` 可让 Windows 启动器使用有控制台的 python.exe 便于诊断。
- **PyInstaller 分发**：Windows 的 `Yuliu.spec` 构建 onedir 可执行目录；macOS 的 `packaging/yuliu_macos.spec` 构建 `.app`（`LSUIElement=true`，菜单栏应用）。GitHub Actions `release.yml` 在版本标签上输出双平台 zip，签名/公证仍需人工补全。
- **后台启动**：CLI `--background` 让 Qt 主循环运行、托盘存在时不显示主窗口；若没有托盘则退回显示窗口。它不依赖自动启动，可单独使用。
- **开机自启**：`autostart.py` 使用当前用户范围的后端。Windows 在进程已提权时用 `schtasks.exe` 注册/刷新当前用户的登录计划任务 `Yuliu Autostart`：登录触发器延迟 10 秒（`PT10S`），`InteractiveToken` + `HighestAvailable` 执行 `[当前解释器或打包 exe, (-m yuliu if source), --background]`，并清理旧的 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `Yuliu` 值；普通权限下仍写该 Run 值作为回退。macOS 写 `~/Library/LaunchAgents/io.yuliu.app.autostart.plist` 并 `launchctl bootstrap`。不安装系统服务或驱动。
- **配置**：`autostart` 默认 `false`（用户明确勾选后才写入 OS 设置）；`continue_in_background` 默认 `true`。保存设置时先尝试 OS 写入，失败则回退复选框与配置并显示错误；已启用时每次启动按当前位置刷新命令。关闭窗口：托盘存在且后台选项开启 → 隐藏；否则退出。
- **安全边界**：自启仍是当前用户范围，不含系统服务、守护进程或隐藏遥测。Windows 管理员模式下计划任务以当前用户、最高权限运行，用于在登录后保持与手动启动一致的管理员权限且不弹出 UAC；普通权限模式只写当前用户 Run 项。macOS 的 LaunchAgent 与 `.app` 路径未真机验收；Windows 已用隔离注册表键和临时计划任务测试写入/读取/删除，真实的注销再登录需人工确认。

## 10. 快捷键捕获与模型来源配置（2026-12-26）

- **快捷键捕获**：`src/yuliu/hotkey_capture.py` 的 ShortcutCaptureButton 使用真实 Qt 按键事件。切换键必须包含一个普通键（字母、数字、Space/Tab/Enter 或 F1–F24）并可带 Ctrl/Alt/Shift/Win；长按键只接受 F1–F24、单个修饰键或 Caps Lock。Esc 取消，非法键显示错误并继续等待。捕获期间按钮发出 capture_state_changed，应用连接到 HotkeyManager.set_capture_mode，使全局热键忽略这期间的按键；保存后仍由原 parse_shortcut / normalize_hold_key / update_bindings 校验与生效。
- **配置字段**：AppConfig 新增 `asr_source`、`asr_model_path`、`asr_service_url`、`asr_service_model`、`asr_download_url` 与 `llm_source`、`llm_model_path`、`llm_service_model`、`llm_download_url`；外部修正服务复用原 `external_llm_url`。缺省来源是 local，两个下载地址默认由模型规格生成；旧配置有 external_llm_url 且没有 llm_source 时迁移为 service。来源不是 service 时，录入的服务 URL 仍保留但不使用。
- **本地模型**：本地识别可指定 sherpa-onnx 模型目录，`resolve_asr_paths` 会查找 tokens.txt、encoder*.onnx、decoder*.onnx、joiner*.onnx（默认安装路径仍优先使用原固定文件名）。本地修正可指定 GGUF 文件，`LlamaServerManager.ensure_running(model_path=...)` 以该文件启动；模型路径变化时在锁内停止旧进程并重启。路径不存在会明确显示错误，不自动改用默认文件。
- **下载**：默认 URL 继续使用带固定 SHA-256 的 ModelInstaller；自定义 `asr_download_url` 可为含四个固定文件名的目录基址（末尾带 /）或 .zip/.tar.bz2/.tar.gz/.tar.xz 压缩包，安全解压并定位模型目录；自定义 `llm_download_url` 必须是 .gguf 直链，存到 models/llm/custom/<url-hash>-<name>。自定义下载不校验固定哈希，只验证 HTTP 成功与 Content-Length（并拒绝过小 GGUF）；下载完成后自动保存模型路径并重新载入。用户显式点击下载，运行中的识别不会临时联网。
- **服务地址**：识别服务走 `src/yuliu/asr_service.py`，向 OpenAI 兼容的 /v1/audio/transcriptions 发送当前累计音频（16 kHz mono WAV，multipart），约每 0.8 秒提交一次并在停止时发最终请求；加载时先用 0.12 秒静音做探测，子进程单次请求超时 1.8 秒，处于控制器 4.0 秒最终等待窗口内。它是伪流式（partial 由重复请求更新），不是 token 级流式。修正服务复用 OpenAI 兼容的 /v1/chat/completions；就绪探测带 YULIU_LLM_API_KEY 先试 /health，失败再回退 `/v1/models`，模型名由 llm_service_model 指定。API key 仅从 YULIU_ASR_API_KEY / YULIU_LLM_API_KEY 环境变量读取，不写入界面配置。
- **隐私状态**：默认识别/修正都在本机；只有用户选择服务地址并保存后，对应音频或文字才会发送到该 URL（可以是远端自建服务）。主窗口“网络”摘要会显示当前是否使用服务地址。模型下载 URL 只在用户点击下载时访问。

## 11. 停止收尾与快捷键冲突检测（2026-12-26）

以下为本轮当时的行为记录；其中“收尾期间用户活动立即中止”和“Windows 全局热键只用 pynput 监听、不消费”已在第 15 节更新。

- **尾音截断根因**：旧 AsrWorker 只在停止后补 0.24 秒静音。用真实 480 ms 模型把 zh_daily.wav 截短 0.2–1.0 秒再送入时，0.24 秒尾静音会丢句尾字：截短 1.0 秒时只得到“带上水和”，尾静音加到 1.2–1.5 秒才得到“…带上水和雨伞”。1.5 秒与 2.5 秒尾静音在 zh_daily、mixed 的 15 个切点结果一致。
- **收尾行为**：worker 在收到哨兵后把尾静音按 100 ms 步进喂入，每步发送变化的部分结果，最后才发 `final=True`；所以停止后文字还能继续补出。控制器的最终 ASR 等待预算从 2.2 秒改为 4.0 秒（`ASR_FINAL_GRACE_SECONDS`），覆盖队列残留、1.5 秒尾音和最终解码；收尾阶段重复 `request_toggle()` 只显示“正在完成最后的识别与修正，请稍候…”，不调用任何 force finish。`shutdown()`、焦点变化、键盘/鼠标活动与写入失败的冻结规则不变。
- **服务模式**：`ServiceAsrWorker` 仍在停止时对全部累计音频发最终请求；4.0 秒控制器预算给 1.8 秒请求超时之外的常规网络留出余量。服务仍是伪流式（见第 10 节与审查报告）。
- **ASR 代次**：`_asr_token` 在每次来源刷新时递增；`load_asr` / `install_asr` 的结果带 token。过期加载完成后不写 `_asr` / controller，而是等任务结束重试当前配置，避免从服务切回本地后旧服务结果覆盖。
- **冲突检测**：新增 `src/yuliu/hotkey_conflicts.py`。`find_hotkey_conflict()` 依次检查：长按键与切换组合重叠（相同、修饰键或普通键）；无修饰键的普通键；常见系统保留组合；Windows 含 Win 键的组合；Windows `RegisterHotKey` 返回 1409（已注册）。捕获完成后与 `hold_enabled` 切换时立刻显示原因，`_collect_config()` 每次保存再次校验并抛出错误，不保存冲突设置；系统级冲突用后立刻 `UnregisterHotKey`。默认 macOS 切换键改为 `cmd+shift+space`，因为 `cmd+alt+space` 是 Finder 搜索。
- **注入事件过滤**：`HotkeyManager._on_press/_on_release` 接受 pynput 的 injected 布尔值。Windows 的 pynput 1.8+ 会传这个标志：自身合成键直接忽略，真实停止组合/点击不再被 `_suppress_after` 的 0.16 s 窗影响；没有标志的平台仍回退旧窗口。
- **边界**：Windows 只探测通过 `RegisterHotKey` 注册的占用，看不到其他程序用低层钩子监听的组合；macOS 只查内置常见保留组合，不做注册探测。语流使用 pynput 监听而不消费按键，全局组合可能同时被前台应用收到。上述限制写进 README、产品决定 D21 与项目审查。
- **审查文档**：[项目审查与改进路线](06-project-review.md) 记录本轮发现、已修复问题以及按优先级排列的后续建议。

## 12. 模型卡片双窗口（2026-12-26）

- **两个独立窗口**：主窗口“模型与修正”页只保留语音识别模型、本地纠错模型两张摘要卡与状态，以及“打开识别模型窗口”“打开本地纠错窗口”按钮。按钮发出请求，由 YuliuApp.open_model_window(kind) 创建各自的 ModelCardsWindow 顶层 QWidget；窗口非模态、可同时打开，关闭即隐藏，App 保留对象复用。
- **卡片数据**：AppConfig 新增 asr_cards、llm_cards 列表与 asr_card_id、llm_card_id。每张卡片字段为 id、name、origin(local/download/service)、path、url、service_model。默认本地模型用虚拟卡片 id=default，不入列表、不可删除。旧 config 没有卡片字段时，from_dict 会按现有来源字段生成等价卡片并设好 id；运行时的 asr_source/asr_model_path/asr_download_url/asr_service_url/asr_service_model 与 llm_* 字段仍是加载模型的唯一来源，apply_card() 把选中卡片映射到这些字段。
- **内置卡片**：桌面启动和保存时通过 `with_builtin_models()` 固定内置来源，旧外部配置仅保留，不提供自定义来源或描述的编辑入口。默认 X-ASR + Qwen，另可选 SenseVoiceSmall 或双开；保留有效的已存模式。
- **语音模型单选、文字校对固定**：语音识别可在 X-ASR 与 SenseVoiceSmall 中二选一，不再支持双开。Qwen3.5-0.8B 固定用于校对；普通听写只使用程序内置的固定校对规则，不携带可配置提示词或模板，旧双开配置回落为 X-ASR。

## 15. Windows 非管理员热键与停止后继续纠错（2026-12-26）

- **Windows 全局快捷键**：`HotkeyManager.start()` 在 win32 上先启动 `WindowsHotkeyListener`。它使用带消息队列的独立守护线程调用 `RegisterHotKey`；切换键注册为 `MOD_CONTROL/MOD_ALT/… | MOD_NOREPEAT`，由系统交付一次 `WM_HOTKEY`；长按键不带 `MOD_NOREPEAT`，重复消息用于 UIPI 下的按住心跳。消息线程用 `SetTimer` 周期检查松开，Timer 回调必须由 `DispatchMessageW` 派发，否则 `GetMessageW` 会取到消息却不调用回调。
- **松开判定**：`HoldReleaseTracker` 在普通窗口轮询 `GetAsyncKeyState`，曾观察到键按下后，下一次读不到即结束长按；如果从未观察到按下（例如 UIPI 阻断了键状态），则以系统键盘重复延迟、重复周期和 `0.18 s` 余量作为判据。收到 pynput 的真实 key-up 时可以提前结束；释放后有 `0.06 s` 冷却，避免已经排队的重复 `WM_HOTKEY` 重新启动会话。
- **回退与设置捕获**：原生注册失败（例如组合已被占用）会记录警告、发出错误提示并保留 pynput 监听；没有在真实桌面上验证该回退能否覆盖所有错误码。快捷键录入期间 `set_capture_mode(True)` 会停止系统注册并让 pynput 忽略按键，退出录入或保存新绑定后再注册，确保配置界面能收到用户按下的组合。
- **停止后的继续纠错**：`FINALIZING` 阶段收到用户键鼠活动、焦点变化或写入失败时，不再调用 `_abort()`。`_writes_blocked` 会阻止继续向目标输入框注入（退格/文字），但定时器继续排空 ASR、最终修正继续推进，`_apply_desired()` 把修正后的文本通过 `preview_changed` 更新主窗口“上次听写”和复制内容；会话在最终修正完成或预算耗尽后正常回到 IDLE。聆听阶段的用户活动与焦点变化仍立即中止会话。该收尾分支不区分触发方式：`request_toggle()`（开启/关闭切换模式）与 `request_hold_stop()`（长按模式）都进入 `_request_stop()` 和同一段 `FINALIZING` 逻辑。
- **已知边界**：以上解决的是全局快捷键检测/控制对普通权限低级钩子的依赖。Windows UIPI 仍禁止普通权限进程向以管理员运行的窗口注入 SendInput 文字；要在该窗口完成输入，目标程序应以普通权限运行，或让语流也以相同权限运行。真正的管理员窗口前台与物理按键组合尚未在本机自动化验证。

## 16. Windows 管理员权限检查（2026-12-26）

- `src/yuliu/system/windows.py` 的 `is_process_elevated()` 通过当前进程令牌的 `TokenElevation` 判断是否已提权，而不是只看账户是否属于 Administrators 组；`WindowsInput.is_elevated()` 对外暴露该结果。令牌查询失败按未提权处理，不阻止应用启动。
- `YuliuApp._refresh_permissions()` 在 Windows 且输入权限正常时记录 `windows_elevation`；未提权则以常驻建议显示在首页提示和设置页权限摘要中，并在首次发现时显示一次警告通知。建议明确说明普通权限应用仍可用，只有需要向以管理员身份运行的应用写入时才建议以管理员身份重新运行，且不将快捷键标记为失败。检测到已提权时沿用原有权限正常摘要，不给出该建议。
- `diagnostics.collect()` 的 `input_permission.elevated` 与 `format_text()` 的“Windows 运行权限”行同步显示已提权或普通权限状态；`--diagnose` 可在不启动窗口时核对。
- 设计上不禁用非管理员模式的全局快捷键；这与第 15 节一致。管理员检查只提供权限建议，Windows UIPI 的文字注入边界仍由 Windows 控制。
