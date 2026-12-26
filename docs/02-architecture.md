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
                              │ 原文立刻显示            │ 双开收尾修正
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
4. `get_caret()` 返回可编辑、非密码、非只读的焦点。

全部通过才打开麦克风、创建流并进入 `listening`。同一时刻只允许一个会话。`request_toggle()` 在聆听中请求停止、在收尾中只提示正在完成（不提前冻结或丢弃）、在空闲时尝试开始；`request_hold_stop()` 只结束长按启动的会话。停止不依赖焦点是否仍在输入框。

以下事件立即中止并冻结会话（不再继续改，不回滚用户已做的按键）：

- `still_same()` 失效、周期性 UIA/AX 探测发现焦点控件变化或只读/密码化；
- 会话中出现不属于停止快捷键前缀的普通按键、鼠标点击（`HotkeyManager.user_activity`）；
- 合成退格/文字失败，或写入前发现焦点改变；
- 单次差异需要回退超过 80 个字符，防止失控删除。

## 3. 识别、稳定前缀与修订

### 3.1 流式识别

- 模型为 X-ASR-zh-en 480 ms 流式 Zipformer transducer，int8 encoder/joiner，自带标点与英文大小写，中英混说，Apache-2.0。由 `sherpa_onnx.OnlineRecognizer.from_transducer` 加载，`model_type="zipformer2"`，greedy 解码，端点检测关闭。
- `asr_mode` 缺省为 `dual`。`sensevoice` 单开只输出最终结果，`default` 单开沿用 X-ASR 实时识别。双开时五语分支按静音分段，最长 20 秒，最多三片在途；复核超时或解码失败保留实时结果。仅低风险标点差异可交本机 Qwen 交换顺序判断，双开或五语单开仅对收尾结果发起整理。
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

稳定规则：raw 连续保持 `stable_hold_ms`（默认 180 ms）后，将前缀提升为稳定前缀；非最终状态下不把不完整的拉丁字母/数字词交给模型，末尾英文词继续作为尾部。如果 ASR 后续修订命中 `corrected_len` 之前的位置，无法安全映射经过任意 AI 改写的文本，因此会丢弃修正映射、重新等待稳定，并忽略带旧 id/范围的 in-flight 结果。安全优先于保留旧修正。

### 3.3 快路径与模型路径

- 快路径 `normalize_fragment()` 立即运行，只做确定性排版：去掉汉字之间和中文标点后的空格；清理句首/停顿处“嗯/呃/额”等填充词；合并有限的常见重复词（我们、这个、就是、我我…）；合并重复标点。它不猜同音字、不改写措辞。
- `_llm_active()` 为真时，`next_request()` 在稳定前缀内优先取到**最后一个短语标点**为止（含该标点）的连续片段；这样从短语边界修正，不把半句话切碎。若没有标点，只有非空格字符数达到 `min_correction_chars`（默认 24）才提交整段稳定前缀；最终化时无论长短补一次。所有请求使用同一套 final 风格 few-shot 提示；**不发送上文**，因为实测 Qwen3.5 0.8B 会把上文并入输出。若模型删掉片段边界标点，客户端会补回原文的边界标点（模型把逗号改成句号则保留模型结果）。
- 同一时刻只有一次模型请求。返回后由 `TranscriptState.accept_correction()` 校验 id、generation、范围、原文；过期或原文已变化的请求无操作。
- 超时（活动中默认 2.2 s；最终 4.5 s）则放弃该请求，快路径文本成为该范围结果，然后继续后续片段或完成。
- 模型/服务不可用连续两次后，本会话停用模型路径，转为只做快路径。

### 3.4 修正守卫

模型经本地 OpenAI 兼容 `/v1/chat/completions` 调用，`temperature=0`，要求只返回改后的片段。响应必须通过 `correction_allowed(raw_fragment, candidate)`：

- 非空、无换行/制表符；长度不能异常扩张（≤ 原长 ×1.6 + 8）或收缩（> 原长 ×0.4 + 4）；
- 不含“作为 AI / 抱歉 / 无法完成 / 以下是修正”等助手解释；
- 与原文 `SequenceMatcher` 相似度 ≥ 0.62；
- 改动字符数（opcodes 累计）不超过 `max(3, min(32, ceil(len(raw)*0.34)+1))`；
- 输出清洗只剥离 Markdown 围栏、常见“修正后：”前缀、成对引号和换行。

这组门槛是保守产品策略，不是语法正确的证明；宁可漏改，也不让模型乱改。

## 4. 原地写入：所有权、差异与平台适配

### 4.1 会话所有权

`_inserted` 是当前会话写入输入框的字符串（从空串开始，不读取也不保存输入框原有内容）。期望文本来自 `TranscriptState.display`，即 corrected 拼接快路径处理的尾部。`compute_edit(current, desired)` 求公共前缀得到 `EditPlan(backspaces, text)`，先发送退格，再发送 Unicode 文字；只可能删除 `_inserted` 中属于本会话的字符。

用户的原有文字、光标之前的内容、剪贴板都属于用户，不读取、不改写。会话结束/中止后 `_frozen=True`，不再写入；迟到的 worker 结果因 generation 不匹配被忽略。

边界：应用不知道目标控件是否截断、自动格式化或自动补全，也无法接管它的撤销栈。如果目标行为与我们以为的写入不一致，后续差异会按 `_inserted` 计算而可能出错；因此聆听时任何实际用户键鼠/焦点变化都会立即冻结并中止会话。停止后的收尾阶段，`_writes_blocked` 只冻结向目标输入框的写入：本地修正、`TranscriptState` 和 `preview_changed` 继续更新，主窗口“上次听写”的复制内容也是最终结果；这次不再向可能已有新内容的输入框发送退格或文字。合成失败在聆听时中止会话，在收尾时同样只冻结写入。首版没有“撤销整段会话”的承诺。

### 4.2 Windows

- 全局快捷键由 `src/yuliu/system/windows_hotkeys.py` 的独立消息线程经 `RegisterHotKey` 注册与分发，不依赖管理员进程的低级键盘钩子。切换键含 `MOD_NOREPEAT`，每次物理按下只产生一个 `WM_HOTKEY`；长按 `F8` 保留系统自动重复，普通窗口通过定时读取 `GetAsyncKeyState` 和 pynput 的 key-up 快速结束，若 UIPI 隐藏键状态，则用自动重复作为“仍按住”的心跳，静默超过系统重复延迟加余量即判定松开。pynput 继续负责键盘/鼠标活动信号和原生注册失败时的回退；原生可用时不再重复发出切换/长按动作。设置页录入快捷键期间会暂停系统注册，保存或取消后再注册，避免系统抢先消费录入按键。原生注册失败会发出提示并退回 pynput 监听。
- 前台窗口、线程焦点与 caret 句柄由 `GetForegroundWindow` / `GetGUIThreadInfo` 快速获取，用于每 80 ms 的 `still_same()` 廉价校验。
- 启动前和约每 320 ms 用 `uiautomation` 的 `GetFocusedControl()` 检查：ControlType 为 Edit/Document/ComboBox、IsEnabled、HasKeyboardFocus、ValueIsReadOnly 不为 True、IsPassword 为 False。不报告只读属性时仅视为未知，不直接拒绝，但明确报告只读或密码时会拒绝。
- Caret 位置来自 UIA TextPattern 选中范围的最后一组边界矩形；取不到时退回控件外接矩形附近。UIA/Win32 返回物理屏幕像素，`overlay.physical_to_qt()` 用当前显示器矩形与 Qt 逻辑 geometry/devicePixelRatio 映射到逻辑坐标（本机 3840×2160 物理 / 1920×1080 逻辑、DPR 2）。
- 文字通过 SendInput 的 `KEYEVENTF_UNICODE` 发 UTF-16 码元；退格用 `VK_BACK`。WinUI RichEdit 会丢弃同一 SendInput 批次里的多个退格，所以实测后改成每个退格单独一对 down/up、间隔 16 ms；Unicode 每 96 字符一批并间隔 1 ms。失败抛出 InputError，控制器中止。

### 4.3 macOS

实现位于 `src/yuliu/system/macos.py`；测试机是 Windows，因此标记为“已实现，未做真机验收”。

- 用 ApplicationServices Accessibility：`AXIsProcessTrusted` 检查权限，`AXUIElementCreateSystemWide` 取 AXFocusedUIElement，接受 AXTextField / AXTextArea / AXSearchField / AXComboBox，拒绝 AXSecureTextField，并尽可能检查 AXValue 是否可设置。
- caret 位置尝试 AXSelectedTextRange + AXBoundsForRange；取不到时回退到控件位置/尺寸角或鼠标位置。
- 文字与退格通过 pynput 的 macOS Controller 发送（底层使用 CGEventKeyboardSetUnicodeString），不经过剪贴板。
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

## 8. 取舍与尚未覆盖

- 不做历史存储或撤销整段；只有内存中的“上次听写”预览和复制。撤销由目标应用承担，且逐字符/退格会打断其撤销栈。
- 不是所有输入框：Windows 依赖 UIAutomation 的控件类型/只读/密码报告；终端、画布、部分 Electron 自定义编辑器可能无法识别而拒绝开始；提权窗口受 UIPI 限制，游戏/远程桌面未覆盖。
- 没有热插拔恢复、领域热词、个人词典 UI、翻译或格式化。
- macOS 仍需真机验收：见 [macOS 验收清单](04-macos-checklist.md)。
- Windows 真实输入验证覆盖了 WinUI Notepad、真实 SendInput Unicode 与退格；浏览器和 Electron 的实际输入兼容性仍需逐应用确认。

## 9. 启动、后台与开机自启（v0.2）

- **启动入口**：`Yuliu.cmd` 双击后确保 `.venv` 与依赖存在，再用 `pythonw.exe -m yuliu` 启动（传 `--background` 可只驻留托盘）；`Yuliu.command` 是 macOS 的等价脚本。`YULIU_LAUNCHER_CONSOLE=1` 可让 Windows 启动器使用有控制台的 python.exe 便于诊断。
- **PyInstaller 分发**：Windows 的 `Yuliu.spec` 构建 onedir 可执行目录；macOS 的 `packaging/yuliu_macos.spec` 构建 `.app`（`LSUIElement=true`，菜单栏应用）。GitHub Actions `release.yml` 在版本标签上输出双平台 zip，签名/公证仍需人工补全。
- **后台启动**：CLI `--background` 让 Qt 主循环运行、托盘存在时不显示主窗口；若没有托盘则退回显示窗口。它不依赖自动启动，可单独使用。
- **开机自启**：`autostart.py` 使用当前用户范围的后端：Windows 写 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `Yuliu` 值；macOS 写 `~/Library/LaunchAgents/io.yuliu.app.autostart.plist` 并 `launchctl bootstrap`。命令统一为 `[当前解释器或打包 exe, (-m yuliu if source), --background]`，不请求管理员权限，不改系统级服务。
- **配置**：`autostart` 默认 `false`（用户明确勾选后才写入 OS 设置）；`continue_in_background` 默认 `true`。保存设置时先尝试 OS 写入，失败则回退复选框与配置并显示错误；已启用时每次启动按当前位置刷新命令。关闭窗口：托盘存在且后台选项开启 → 隐藏；否则退出。
- **安全边界**：自启是当前用户登录项，不含管理员、守护进程或隐藏遥测。macOS 的 LaunchAgent 与 `.app` 路径未真机验收；Windows 用隔离注册表键单元测试了写入/读取/删除，真实的注销再登录需人工确认。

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
- **添加卡片**：CardEditorDialog 默认选“从 URL 下载模型”，下载 URL 预填 default_asr_download_url() / default_llm_download_url()；用户可改 URL 与名称。确认后 App 添加并设为当前，再走既有 _on_asr_action() / _on_llm_action() 的下载流程；安装成功回调把实际路径写回当前 download 卡片的 path。下载 URL 为空回退默认 URL。也可选“已下载的模型”（默认模型与 models/asr/custom 目录、models/llm/custom/*.gguf 的发现列表，另有浏览按钮）或“服务地址”。
- **服务地址默认值**：识别默认 http://127.0.0.1:8000/v1、模型名 whisper-1；修正默认 http://127.0.0.1:11434/v1、模型名 yuliu-local。编辑时各地址字段拥有各自的默认，不会把服务 URL 串到下载 URL 输入框。服务 URL、服务模型名为空都回退各自默认；服务请求仍走第 10 节的 OpenAI 兼容协议与 API key 环境变量。
- **设为当前/配置/删除**：卡片操作通过 App 的 use/add/update/delete_model_card 修改配置后调用 _on_settings_saved() 保存与刷新；状态改变由 MainWindow.model_state_changed 信号刷新窗口，避免显示旧状态。删除当前卡片时 apply_card(default) 回到默认本地模型；删除非当前只改列表。配置卡片使用同一 CardEditorDialog，可看到已下载模型下拉列表、URL 和默认值。
- **边界**：默认服务 URL 只是本地约定，仍需对应服务实际运行；自定义 URL 与本地模型的完整性、许可由用户负责。默认卡片/同名本地模型选择在 UI 中可能视觉重复，但路径与列表项可区分。该窗只管理模型/服务，不改快捷键或其他设置。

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
