# 测试与实测报告

测试日期：2026-12-25；配置升级、停止收尾与冲突检测补充测试：2026-12-26（Asia/Shanghai）。测试机：Windows 11（10.0.26200）、AMD Ryzen 9 9900X（12 核 24 线程）、64 GB 内存、显示 3840×2160（Qt 逻辑坐标 1920×1080、DPR 2）。软件：Python 3.14.11、PySide6 6.12.1、sherpa-onnx 2.0.4、llama.cpp b13710、X-ASR 480 ms int8 punct、Qwen3.5 0.8B Instruct Q4_K_M。

## 1. 结论

- Windows 上，离线流式识别、真实模型修正、稳定前缀上屏逻辑和收尾全部跑通；真实 Windows 输入注入与 UIA 焦点识别也在 WinUI Notepad 中验证过。
- macOS 代码路径、运行时下载配置和验收清单已准备，但**没有 macOS 真机测试证据**。
- 根据用户要求，后续测试不抢占前台：真实输入验证之后的测试都使用离屏 Qt、模拟输入字段、WAV 音频和本机回环模型。

## 2. 自动化测试

命令：

    .\.venv\Scripts\python.exe -m pytest -o addopts='' tests -q

结果：**70 passed**（2026-12-26 模型卡片双窗口后的最近一次全量运行，约 8.2 秒；v0.1 时为 41 项）。覆盖：

- 稳定前缀、请求范围按短语标点吸附、24 字符无标点阈值、修订导致旧映射失效与 fallback；
- 最小差异编辑、UTF-16 代理对、80 次退格上限；
- 快捷键解析、切换键防连发、长按状态、修饰键前缀不误判为用户活动、自身注入事件抑制；
- 控制器门禁（无麦克风/非可编辑不启动）、部分结果上屏、停止收尾、焦点丢失/用户活动立即冻结、迟到结果忽略、修正接受/拒绝/超时/服务失败降级；
- Range 下载器的并发分块、校验、取消、阻止坏哈希；用本地 HTTP 服务器测试；
- OpenAI 兼容本地服务的鉴权头、temperature=0、接受/拒绝路径、健康检查、边界标点补回；
- 配置往返、损坏 JSON 容错、原子保存；
- 自启：后台启动命令、macOS LaunchAgent plist 写入/移除（不调用 launchctl 的单元测试）、Windows 隔离注册表键的写入/读取/删除；
- 模型来源：自定义 ASR 目录基址/压缩包下载与解压、encoder/decoder/joiner 文件名发现、自定义 GGUF 下载与扩展名校验、下载 URL 校验；
- ASR 服务：OpenAI 兼容 multipart WAV 请求、模型字段、健康探测、部分结果与最终结果事件；
- 配置迁移：旧的 external_llm_url 自动选择 llm_source=service；快捷键捕获模式下全局热键被暂停并清空按下状态；
- 模型卡片：默认地址回退、卡片应用到旧运行时字段、卡片规范化去重、旧配置迁移、已下载模型发现（见第 13 节）；
- 快捷键冲突：切换键/长按键重叠、修饰键冲突、无修饰键普通键、系统保留组合；Windows 真实 RegisterHotKey 已注册冲突；
- 停止收尾：重复停止不跳过收尾、4.0 秒最终 ASR 宽限、停止后最终修正、ASR 1.5 秒尾静音的分步部分结果与最终事件。

## 3. 识别性能（X-ASR 480 ms int8）

命令：`python -m yuliu --benchmark .test-home/audio/zh_meeting.wav --realtime`。测试音频为 Windows SAPI 中文 TTS 生成的 9.1 秒语料，语速与停顿仅作基准，不代表所有口音。

| 指标 | 实测 |
| --- | --- |
| 模型加载 | 1.41 s |
| 9.1 s 音频离线处理 | 0.366 s，RTF **0.0403**（约 24.8 倍实时） |
| 实时喂入时首个部分结果 | 1.518 s（TTS 首次非静音在 0.14 s，故从发声起约 1.38 s） |
| 部分结果更新 | 共 15 次，约每 0.48–0.50 s 一次；模型解码计算紧跟输入，额外解码延迟很低 |
| 最后一块音频结束到最终 raw | 0.019 s（旧 0.24 s 尾静音时的测量；2026-12-26 改为 1.5 s 尾静音，见第 12 节） |
| 示例 raw | 嗯， 我们明天上午十点在会议室讨论这个项目， 请把第三季度的预算发给小王 |

X-ASR 在 480 ms 分块、100 ms 音频块下，首个部分结果约为发声后 1.3–1.5 s；把它描述为“端到端 480 ms”是不准确的。部分结果更新节奏主要受 480 ms 分块与当前句子上下文影响。语流先上屏、再修正，不会把 LLM 延迟加到原始识别链路上。

## 4. 真正模型端到端（离线，不占前台）

方式：`scripts/e2e_offline.py` 使用**真实 StreamingAsr、真实 llama-server、真实 Qwen3.5 修正**，把 WAV 按 100 ms 实时喂给控制器；输入字段用内存假实现记录每次 insert/backspace。它验证识别→稳定→修正→最小差异→最终文本，不验证操作系统焦点和真实键盘事件。

| WAV | 最终文本 | 首个部分结果 | 停止→空闲（含最终模型） | 修正尝试/接受 | 模型延迟 |
| --- | --- | --- | --- | --- | --- |
| zh_meeting（9.1 s） | 我们明天上午十点在会议室讨论这个项目。请把第三季度的预算发给小王 | 1.52 s | 252 ms | 2 / 2 | 398, 181 ms |
| zh_daily（8.24 s） | 今天天气不错。我们下午去公园散步吧。记得带上水和雨伞。 | 1.53 s | 295 ms | 3 / 2（1 次被差异守卫拒绝） | 337, 288, 190 ms |
| mixed（7.01 s） | 请把今天的 meeting notes 发到我的邮箱。下周一我们再 review 一下。 | 1.12 s | 243 ms | 2 / 2 | 423, 209 ms |

关闭模型时的 zh_meeting 快路径结果：`我们明天上午十点在会议室讨论这个项目，请把第三季度的预算发给小王`；停止→空闲 21 ms。快路径保留原标点，模型路径把句中逗号改成句号只是可接受的格式选择。

来自实测的修正策略调整：

1. 小模型若收到上文，Qwen3.5 0.8B 有时会把上文并入输出，因此产品请求**不发送上文**。只对当前短语做修正。
2. 逐 6 字提交会把短语切碎，模型曾把“我们明天上午”改成“我们明天上午开会”或把“的预算发给小王”改成“我们的预算发给小王。”。因此非最终请求只在**短语标点边界**切分；没有标点时至少 24 个非空格字符才提交。最终化时再提交剩余部分。
3. 模型有时删掉片段边界的逗号，导致拼接后丢标点；现在客户端补回原边界标点，或在模型把逗号改成句号时保留模型结果。
4. 小模型对 0.5B 与 2.5-1.5B 的测试出现“原文：”前缀、整段上文复述、英文术语被改写等情况，因此最终采用 0.8B Qwen3.5 + 严格守卫，而不是更大却更爱改写的基础模型（见第 6 节）。

## 5. 真实 Windows 输入验证（在限制前台测试之前进行）

环境：Windows 11 新建的 WinUI Notepad；输入框是 UIA 的 `DocumentControl:RichEditD2DPT`。测试完成后关闭了测试窗口。

- `WindowsInput.get_caret()` 返回可编辑、非密码、非只读，坐标来自 TextPattern 选区矩形；`still_same()` 在写入后仍为真。
- `type_text("你好，world 123。")` 后 Notepad 文本精确等于输入串，证明 Unicode SendInput、中文、英文与标点都可用。
- 连续 5 次**间隔约 15 ms 的单次退格**精确删除 5 个字符；把 5 个退格放进同一个 SendInput 批次时 WinUI 只删除了一部分，因此生产实现改为每个退格一对 down/up、间隔 16 ms。
- 物理像素到 Qt 逻辑坐标的映射（436,540,71 → 218,270,36；3800,2100,40 → 1900,1050,20）与 DPR=2 屏幕一致。
- 尚未对真实浏览器/Electron 输入框、实际屏幕上的悬浮胶囊可见性、点击穿透进行人工验收。按“不要挤占前台”的要求，未继续运行会抢焦点的测试。

### 5.1 打包程序冒烟

PyInstaller 6.22.3 的 Windows onedir 构建成功（dist/Yuliu，约 193 MB）。在 QT_QPA_PLATFORM=offscreen、YULIU_DISABLE_HOTKEYS=1、YULIU_DISABLE_TRAY=1、独立 YULIU_HOME 下启动 dist/Yuliu/Yuliu.exe：进程存活，日志依次出现 task_finished key=start_llm:1 ok=True 与 task_finished key=load_asr ok=True，证明打包环境包含 sherpa-onnx、sounddevice、pynput、uiautomation、PySide6 及 llama-server 启动所需代码。未用打包程序做真实前台操作；强制结束父进程可能留下 orphan llama-server，本次测试后已清理，正常通过托盘退出会在 cleanup 中停止子进程。

## 6. 修正模型选择记录

在同一台 Ryzen 9 9900X 主机上用 llama.cpp b13710、纯 CPU、同一组中文/中英混说纠错样例测试：

- Qwen2.5 0.5B Q4_K_M：约 150–320 ms，但经常只输出“原文：…”、漏改同音字或把英文术语翻译成中文；不采用。
- Qwen2.5 1.5B Q4_K_M：约 180–500 ms，仍会在上下文存在时复述上文，或把“我觉的”改成“我觉得”却带“原文：”前缀；不采用。
- **Qwen3.5 0.8B Instruct Q4_K_M**（llama.cpp 禁用 reasoning，few-shot，无上下文）：正确例子包括“我在座项目汇报”→“我在做项目汇报”、“他门…”→“他们…”、“我觉的…”→“我觉得…”，保留 meeting notes/review，补全标点；常见短请求约 **0.13–0.43 s**。偶有漏改（如“新形”），保守漏改优于误改。采用。
- 守卫会拒绝扩写、翻译、低相似度或编辑预算过大的结果；E2E 中实际观察到 1 次拒绝并保留原文。

## 7. 复现与限制

- 自动化：`pytest`（无需模型，约 6 秒）。
- CLI 诊断：`python -m yuliu --diagnose`、`--list-devices`；转写/基准：`--transcribe WAV`、`--benchmark WAV [--realtime]`。
- 上述 E2E/模型测试依赖本机已下载的模型，不在仓库内；WAV 是本地 TTS 生成，不提交到仓库。
- macOS、不同 Windows 输入法/浏览器、蓝牙延迟、低端 CPU 上的 p95 尚未验证；不要把 Windows 本机的实测值外推为跨平台 SLA。
- 首次安装/首次载入的耗时因网络、杀毒扫描和磁盘而波动。

## 8. v0.2 增量验证：一键启动、后台与开机自启

- 全量 pytest：**44 passed**。`test_autostart.py` 验证：`--background` 命令形态（含 frozen exe 分支）；macOS LaunchAgent plist 的 `RunAtLoad`/`ProgramArguments` 往返；Windows 在 `HKCU\Software\YuliuTests\...` 隔离键下写入、读回 `--background` 命令、删除（测试后清理）。
- 真实 Windows 当前用户 Run 键：生产 `get_autostart_manager()` 初始为未启用；临时 `set_enabled(True)` 后读回 `pythonw.exe -m yuliu --background`，随即 `set_enabled(False)` 并确认恢复为未启用（未保留自启项；未实际注销/登录）。
- 离屏应用烟测（Qt offscreen、禁用托盘/热键、假 autostart 后端、独立 YULIU_HOME）：
  - 初始 autostart=false、continue_in_background=true，设置页两个复选框状态正确；
  - 勾选自启并取消“关闭后后台运行”保存 → 假后端调用 `[True]`，配置落盘 `autostart=true, continue_in_background=false`；再取消自启 → 调用 `[True, False]`、配置为 false；
  - 假后端抛错时回滚：配置/复选框回到 false，notice 显示“其他设置已保存，但开机自启更新失败…”；
  - 不支持平台调用 `set_autostart_availability(False)` 后复选框禁用且未勾选。
- 源码一键启动：`cmd /c "set YULIU_LAUNCHER_CONSOLE=1&& Yuliu.cmd --version"` 返回 0.2.0、退出码 0；venv 中存在 pythonw.exe。macOS `.command` 用 Git Bash `bash -n` 语法检查通过（未在 macOS 运行）。
- Windows onedir（PyInstaller 6.22.3）在 v0.2 代码上重建成功（dist/Yuliu 约 192.7 MB 十进制 / 183.7 MiB）。在 Qt offscreen、禁用热键/托盘、独立 YULIU_HOME 下启动 dist/Yuliu/Yuliu.exe，日志出现 `app_start version=0.2.0`、`task_finished key=start_llm:1 ok=True` 与 `task_finished key=load_asr ok=True`，进程保持存活；之后已清理测试进程。
- 单文件 `dist/YuliuPortable.exe`（73.6 MB，PyInstaller onefile）同样在 v0.2 上构建成功。在独立 YULIU_HOME、Qt offscreen、禁用热键/托盘下，先以关闭修正的配置启动，约 4.2 秒后日志出现 `app_start version=0.2.0` 与 `load_asr ok=True`；再以开启修正的配置启动，约 4.5 秒后出现 `load_asr ok=True` 与 `start_llm:1 ok=True`。macOS `.app` 的 release workflow 与 spec 仍未在真实 GitHub Actions / Apple Silicon 上运行。
- 真实 Windows 托盘模式后台启动：用 `.venv\Scripts\pythonw.exe -m yuliu --background`（真实 QPA，不禁用托盘；禁用热键、独立 home、关闭修正），约 2.3 秒后日志出现 `started_hidden_in_background` 与 `task_finished key=load_asr ok=True`，进程存活；关闭窗口后保持后台时只对 warn/error 显示托盘气泡，例行的 info/success 不再打扰。
- 架构检查：cleararch `--scope full --include deps,cycles,metrics` 达到 standard（0 blocking）；2 个非阻断指标警告 MET-03/MET-05 对应 `src/yuliu/system` 的平台适配层（A=0.08、I=0.00、D=0.92），有意保持低抽象、被上层依赖的薄适配器；5 个语义审查结论已记录在 ADR（arch_record_decision）。

## 9. 模型复评（2026-12-26，v0.2 修订）

用户要求“尽量用好一点，也不要太大”。我们在本机实测了更强候选，没有仅按参数选型。完整决策与候选来源见 [ADR 0003](adr/0003-model-upgrade-recheck.md)；以下是测试记录。

### 9.1 ASR：X-ASR 480 ms vs 960 ms int8

- 语料：15 条本地 TTS（3 条原有 + 12 条新增，含中英混说、数字与长句）；每档 481 个去标点归一化参考字符；另做 10 dB、5 dB 加性白噪声。TTS 小样本不是公开验证集。
- 480 ms：干净/10 dB/5 dB CER 为 **0.83% / 2.08% / 4.37%**；960 ms 在 0.24 s 尾静音时丢句尾，CER 2.91% / 3.95% / 6.65%。
- 960 ms 把尾部静音加到 1.5 s 后 CER 为 1.04% / 2.08% / 4.78%，没有优于 480 ms；实时样例首部分结果 2.02 / 1.12 / 2.02 s，而 480 ms 为 1.52 / 1.12 / 1.52 s。官方公开基准 960 ms 略好，但本任务上换来的延迟代价更大。
- 结论：不换 ASR 默认，不新增 960 ms 下载。当时认为 480 ms 不需要增加尾静音预算；2026-12-26 的句尾切点实验发现截短语音时 0.24 s 同样会丢句尾字（见第 12 节），因此保持默认模型，但把停止后的尾静音统一提高到 1.5 s。

### 9.2 LLM：0.8B Q4、0.8B Q8、2B Q4

18 个固定片段：8 个含同音错字、9 个无错（英文术语、数字、否定、路径等）、1 个提示注入。按去标点/空格的规范化文本统计“修对 / 漏改 / 误改”；所有候选在 9 个无错样例上均保持内容不变，提示注入均被守卫拒绝，没有进入候选文本。

| 模型与提示 | 文件大小 | 修对 / 漏改 / 误改 | 中位延迟（ms） |
| --- | ---: | --- | ---: |
| 0.8B Q4_K_M，旧提示 | 552.8 MiB | 5 / 3 / 0 | 161.4 |
| **0.8B Q4_K_M，新提示（采用）** | **552.8 MiB** | **6 / 2 / 0** | **175.6** |
| 0.8B Q8_0，新提示 | 796.6 MiB | 6 / 2 / 0 | 205.5 |
| 2B Q4_K_M，新提示 | 1331.5 MiB | 5 / 2 / 1 | 267.5 |
| 2B Q4_K_M，旧提示 | 1331.5 MiB | 4 / 3 / 1 | 271.9 |

- 延迟为同一台 Ryzen 9 9900X、8 线程、llama.cpp b13710、纯 CPU 的实测；模型装载均在约 1 秒级。2B 把“应该”改成“该”的变化被模型守卫接受，说明更大参数并不必然更安全。
- 采用的最小改动：仅将 `SYSTEM_PROMPT_FINAL` 改为更明确的检查清单和同音错字示例，不放宽任何输出守卫；0.8B Q4 的修对数从 5/8 提升到 6/8，无错样例未见误改。0.8B Q8 没有新增收益且更慢，2B 体积与延迟更高，因此都不进入默认。
- 用户如需更大模型，仍可用模型页的修正“服务地址”指向本机或自建的 Ollama / llama.cpp；这不会更改默认下载体积。

### 9.3 新提示后的真实离线 E2E

更新提示后重新运行三段真实 WAV（真实 X-ASR 与真实 Qwen3.5 0.8B，内存假输入框，不抢前台）：

| WAV | 最终文字 | 首部分（ms） | 停止→空闲（ms） | 修正（应用/尝试） | 请求延迟（ms） |
| --- | --- | ---: | ---: | --- | --- |
| zh_meeting | 我们明天上午十点在会议室讨论这个项目。请把第三季度的预算发给小王 | 1530.9 | 303.5 | 2/2 | 390.8, 179.6 |
| mixed | 请把今天的 meeting notes 发到我的邮箱。下周一我们再 review 一下 | 1133.9 | 179.2 | 2/2 | 401.7, 156.2 |
| zh_daily | 今天天气不错。我们下午去公园散步吧。记得带上水和雨伞。 | 1530.9 | 263.1 | 2/3，1 次被守卫拒绝 | 335.8, 236.6, 151.7 |

- 提示修改后全量 pytest 仍为 **44 passed**。
- 大候选的下载只放在忽略的 `.test-home` 用于评测，没有加入安装清单或仓库；[许可清单](05-licenses.md) 中的默认组件许可不变。模型复评不改变默认模型体积（ASR 约 161 MiB + LLM 553 MiB）。

## 10. 悬浮胶囊迷你化（2026-12-26）

- 几何：窗口固定尺寸 **236×56 → 164×38 逻辑像素**（面积约 47%，减少约 53%）；Orb 半径 17→11，圆心 x 30→22，字号 14→12 px，圆角 24→19，星芒基准半径 3.0→2.2；文字区域改为 x=41 到 w−10。悬停定位偏移、33 ms 动画定时器、显示/淡出规则保持不变。
- 拒绝提示缩短为最多 8 个汉字（如“当前不在输入框内”“密码框不支持听写”“无法读取输入焦点”，兜底截断为 8 字 + 省略号），同时对 rejected 文字使用 `QFontMetrics.elidedText` 做绘制前截断保护。
- 离屏验证（Qt offscreen，不显示窗口、不抢前台）：真实控件尺寸读取为 164×38；`WindowTransparentForInput`、`WindowDoesNotAcceptFocus`、`WA_ShowWithoutActivating`、`WA_TransparentForMouseEvents` 仍全部为真；样式字体下各状态文字和短错误提示的实测宽度为 24–96 px，均不超过可用宽度 113 px；`grab()` 得到 164×38 位图。
- `scripts/render_screenshots.py` 在离屏环境重新生成 5 张文档截图（home、home-listening、models、settings、overlay-states），`overlay-states.png` 已人工检查：四个状态完整、无文字截断；图片按放大展示，图头标注真实迷你尺寸。
- 既有 44 项 pytest 通过；没有新增依赖，也没有更改点击穿透、不抢焦点或定位规则。

## 11. 快捷键捕获与模型来源配置（2026-12-26）

- 全量 pytest：**54 passed**（约 7.5 秒）。新增 `tests/test_model_sources.py`（5 项：基址下载、嵌套压缩包解压、GGUF 直链、encoder/joiner 文件名发现、URL 校验）、`tests/test_asr_service.py`（3 项：URL 规则、multipart 请求、ServiceAsr worker 部分/最终事件）、快捷键捕获模式测试与旧配置迁移测试。
- **快捷键捕获实际按键**（Qt offscreen，QTest 发送按键，未显示窗口）：
  - Ctrl+Shift+F9 → 值为 `ctrl+shift+f9`，状态信号 [True, False]；Space → `space`；Esc 取消并保留原值。
  - hold 按钮 F9 → `f9`；单按 Ctrl → `ctrl`；按 A 被拒绝（错误提示为“长按键请使用 F1-F24 或 Ctrl/Alt/Shift/⌘…”），不改变已存值；Esc 取消。
  - 在 MainWindow 中点击按钮录入后，`_collect_config()` 读到新快捷键；连接 `shortcut_capture_changed` 的 HotkeyManager 在录入期间 `_capture_mode` 为真，结束后为假；长按被禁用时按钮禁用；重置恢复 Ctrl+Alt+Space / F8。
- **默认配置免输入**（全新 YULIU_HOME，实际已安装模型，Qt offscreen）：两个来源下拉默认 local；模型目录/服务地址为空；两个下载 URL 输入框等于由模型规格生成的当前默认 URL；点击“保存模型配置”直接成功，配置保存后 `StreamingAsr` 与本地 Qwen 修正服务均进入 ready。没有重新走一遍公网下载；默认字段取自此前已验证安装的同一 ModelInstaller URL。
- **自定义 URL 下载并自动配置**（本地回环 HTTP 服务充当在线模型源；使用真实 ASR 文件与真实 579 MB GGUF，Qt offscreen）：
  - 把识别下载 URL 设为 `http://127.0.0.1:<port>/asr/`、修正 URL 设为 `…/custom.gguf`；初始状态 missing。
  - 触发识别下载：下载四个模型文件、校验、自动把 `models/asr/custom/<hash>` 写入 `asr_model_path`，随后 `StreamingAsr` 载入 ready；界面模型目录等于保存的路径。
  - 触发修正下载：运行时已安装时下载 GGUF 到 `models/llm/custom/<hash>-custom.gguf`，自动写入 `llm_model_path`，llama-server `_active_model` 等于该路径，状态 ready；界面与配置文件一致。测试后已删除 custom 目录。
- **两个模型切换服务地址 / 本地模型地址**（本地回环假服务，Qt offscreen）：
  - 初始本地模型 ready；在模型页把两个来源切换到服务地址并保存：ASR 装载 `ServiceAsr`（服务模型名 mock-whisper，探测请求成功）；修正服务 /health 成功后 `LocalChatCorrector.model == "mock-chat"`，状态 external。
  - ServiceAsr 的 worker 在 0.2 秒音频后发出 (部分文本, final=False)，追加音频并停止后发出 (完整识别文本, final=True)，证明是真正的部分→最终更新。
  - 再切回本地模型并分别填入实际 ASR 目录与 GGUF 文件地址：两者 ready；`StreamingAsr.model_dir` 与 `LlamaServerManager._active_model` 精确等于选择的路径，配置文件保存这两个路径。
- **范围与限制**：服务协议按 OpenAI 兼容接口实测，未测试远端商业服务或其他自定义协议；ASR 服务额外延迟/质量取决于所选服务，尚未形成生产基准；自定义下载只校验 HTTP 成功与 Content-Length，不具固定 SHA-256，需要用户信任来源；自定义 ASR 目录需包含 tokens.txt 与 encoder/decoder/joiner ONNX 文件。

## 12. 停止收尾与快捷键冲突（2026-12-26）

- 全量 pytest（当轮）：**65 passed**（约 8.2 秒；上一轮 54 项，新增 11 项）。新增 `tests/test_hotkey_conflicts.py`（3 项）、3 项 controller 测试（重复停止、最终 ASR 宽限、停止后最终修正）、2 项 `tests/test_asr_drain.py`（尾静音步进、worker 在 final 前发新增部分结果）与 2 项 `tests/test_hotkeys.py`（injected 过滤与点击）。
- **尾音截断的真实模型对照**（离屏，不显示窗口；X-ASR 480 ms int8）：
  - 用 `zh_daily.wav`（8.245 s）裁掉最后 0.2/0.3/0.4/0.5/0.7/1.0 s 再离线解码。旧 0.24 s 尾静音在多个切点丢句尾：例如裁掉 1.0 s 时，0.24 s 尾音只到“…带上水和”，1.2–1.5 s 尾音才得到“…带上水和雨伞”。
  - 对 `zh_daily.wav` 与 `mixed.wav` 各 15 个切点（裁掉 0.1–1.5 s）比较：1.5 s 与 2.5 s 尾静音的最终文本全部一致。小规模 TTS 语料，不代表所有口音或所有模型。
  - 用真实 `AsrWorker`：裁掉 0.5 s / 1.0 s 的音频排队后发哨兵，worker 以 100 ms 步进喂尾静音并逐步发部分结果；两个切点的最终文本都包含完整“带上水和雨伞”，哨兵到 final 的墙钟约 0.27 s（尾音是离线批量喂入，不是实时等待 1.5 s）。
  - 控制器级离屏回归：裁掉最后 1 s 后停止并立即再按一次切换键，状态保持 finalizing（没有强制结束）；最终状态 idle，输入文本补全“带上水和雨伞”。本轮用真实 ASR、假输入字段，没有注入真实前台。
  - 预算是 1.5 s（`FINAL_DRAIN_SECONDS`）与最终 ASR 宽限 4.0 s（`ASR_FINAL_GRACE_SECONDS`）；单元测试验证 3.9 s 仍等待、4.1 s 才走保底。最终修正超时未放宽。
- **快捷键冲突**（Qt offscreen + QTest 直接给按钮发按键，没有动真实全局键盘）：
  - 内建规则：默认 Ctrl+Alt+Space / F8 无冲突；切换键 F8 与长按键 F8 报“相同”；切换键含长按键 F8 报重叠；长按键是切换修饰键报冲突；无修饰键的 A 报“正常键盘”；Alt+Tab 报系统保留；Windows 上 Win 组合被拒绝；禁用长按后相应冲突消失。
  - Windows 真实 API：先 `RegisterHotKey(None, id, Ctrl+Alt+Shift, F12)`，`find_hotkey_conflict("ctrl+alt+shift+f12", "f8")` 报已被其他程序注册；`UnregisterHotKey` 后返回 None。测试在本进程内完成并立即释放。
  - MainWindow：捕获 ctrl+alt+f8（与默认长按 F8 重叠）后错误保留可见、`_collect_config()` 抛 ValueError 阻止保存；改成 ctrl+shift+f9 后清空；长按 Ctrl 查到修饰键冲突；用 `RegisterHotKey` 占用 F11 时捕获 Ctrl+Alt+Shift+F11 收到“其他程序注册”提示；取消长按键后错误隐藏。旧快捷键捕获 smoke 仍通过。
  - 默认 macOS 快捷键从 cmd+alt+space 改为 cmd+shift+space；单元测试确认旧默认会被 macOS 保留列表命中、新默认不会（Windows 上只验证规则，未跑 macOS 真机）。
- **修正服务就绪**：`check_llm_health()` 现在发送 `YULIU_LLM_API_KEY`，先试 `/health`，失败再用带鉴权的 OpenAI 兼容 `/v1/models`；新单测模拟“/health 503、/v1/models 需 Bearer”的服务器，无 key 为 false、带正确 key 为 true。
- **注入窗口**：`HotkeyManager._on_press/_on_release` 接受 pynput 1.8+ 的 injected 布尔值；Windows 上注入事件直接忽略，真实停止组合/点击不再被 `_suppress_after` 的 0.16 s 窗吞掉；没有该标志的平台回退原时间窗。新增 2 项单测（注入事件被忽略、窗内真实组合与点击立即可用）；离屏探测确认 pynput 1.8.2 回调能收到 injected 值，未发真实全局键。
- **ASR 切换竞态**：离屏测试先把识别源切到延迟 1.3 s 的本地回环服务，在旧加载仍运行时立刻切回本地默认；旧 ServiceAsr 完成时 token 已过期，未进入 controller（set_asr 历史无 ServiceAsr），随后自动重载当前配置为 StreamingAsr 并 ready。`load_asr` / `install_asr` 都带代次 token。
- **限制**：冲突检测看不到低层键盘钩子注册的组合；macOS 只有静态常见组合列表。pynput 监听不会拦截/消费按键，因此前台应用仍可能收到全局组合。全部离屏与回环验证，未使用用户正在运行的实例，也未把测试热键留为注册状态。

## 13. 模型卡片双窗口与替代 URL/服务（2026-12-26）

- 全量 pytest：**70 passed**（8.13 秒；新增 5 项 `tests/test_model_cards.py`）。测试卡片默认地址回退、service/local/download 到运行时字段的映射、重复/非法 id 处理、旧配置迁移、已下载模型发现。
- **两个窗口**（Qt offscreen，不显示桌面窗口、不抢前台）：YuliuApp.open_model_window("asr") 与 ("llm") 返回两个不同的 ModelCardsWindow 顶层 QWidget，标题分别为“语流 · 语音识别模型”“语流 · 本地纠错模型”；初始各有 1 张默认卡片且标记使用中。主窗口“模型与修正”仅保留两张摘要与“打开…模型窗口”入口。新截图 `models.png、models-asr.png、models-llm.png` 已离屏渲染并检查。
- **默认值无需输入**：新建卡片对话框默认走“从 URL 下载模型”，识别/修正的下载 URL 分别等于默认模型 URL；切到服务地址时 URL 默认分别为 http://127.0.0.1:8000/v1 与 http://127.0.0.1:11434/v1，模型名默认分别是 whisper-1 与 yuliu-local；清空 URL 后 _collect_card() 仍回退这些默认值。默认 URL 卡片在名称不改、URL 不改的情况下添加成功并保持/进入 ready。默认模型也可直接从已下载模型下拉中选。
- **默认 URL 可达性**（不重新下载公网文件，只发 HEAD）：默认 ASR 的 tokens/decoder/joiner/encoder 分别返回 Content-Length 58806 / 11309084 / 2581422 / 155278641；默认 LLM 返回 579615840。与已有真实默认模型实际载入 ready 一起验证“默认可接通”。ASR 目录基址本身的 HEAD 返回 0（目录无 Content-Length，属预期）。
- **已下载模型选择**：在 models/asr/custom/alt-card-model 放置与默认模型同内容的第二份硬链接模型；对话框下拉出现“alt-card-model · 已下载”。选择后添加卡片，StreamingAsr.model_dir 精确等于该目录，状态 ready。
- **其他识别 URL**：127.0.0.1:8000 上的本地 HTTP 服务器通过 /asr_alt/ 提供真实的四个 X-ASR 模型文件；对话框填该 URL、保存卡片后，下载到 models/asr/custom/<hash>、自动成为当前、StreamingAsr 从该目录载入 ready；卡片 path 与配置一致。
- **其他识别服务/默认服务地址**：同一回环服务器：
  - 服务 URL 与模型名都清空时，卡片回退 http://127.0.0.1:8000/v1 / whisper-1，ServiceAsr 探测成功、ready；直接以当前 provider 发送一段音频，最终事件文本为“第三方识别服务文本”。
  - 另一个服务地址 http://127.0.0.1:8000/alt-v1、服务模型 alt-whisper 添加后 ready，ServiceAsr.model == "alt-whisper"。
  - 用默认卡片切回本地默认模型为 ready；删除非当前的自定义卡片后列表正确移除。
- **本地纠错**：默认本地 Qwen 模型 ready（corrector model yuliu-local）。在 127.0.0.1:11434 起回环服务器：
  - 服务 URL 与模型名清空 → 回退 http://127.0.0.1:11434/v1 / yuliu-local；/health 200 后 state external；用当前 corrector 调一次 /v1/chat/completions，model_used=True。
  - “其他 LLM URL”：/alt.gguf 提供真实 579615840 字节 Qwen GGUF，卡片 URL 下载到 models/llm/custom/<hash>-alt.gguf；下载完成后 automatic 状态 ready、_llm_manager._active_model 等于该路径、卡片 path 同步。
  - use_model_card("llm", "default") 切回默认：状态 ready，active_model 为默认 Qwen 文件。测试后删除 custom 目录，只保留用户运行中的既有 llama-server。
- **重建包**：本轮提交后重建 `dist/Yuliu/Yuliu.exe` 与 `dist/YuliuPortable.exe`（73.7 MB）；Qt offscreen、独立临时 home 下两者都记录 app_start、load_asr ok=True、start_llm ok=True；测试只清理了本轮新建的 llama-server/便携进程，用户 01:26 启动的源运行实例未被终止。
- **范围/限制**：快速回归使用离屏 Qt 和 127.0.0.1 的本地 HTTP 假服务（为验证默认服务地址临时占用 8000/11434，端口当时空闲，测试后关闭）；没有真实外部商业服务、macOS 或真实用户网页测试。默认 URL 未重新公网下载，仅 HEAD 核对 Content-Length + 已有默认模型载入；自定义下载无固定 SHA-256。全局热键与服务的长会话风险仍见审查报告。

## 14. v0.3.0 发布构建与发布流程（2026-12-26）

- 版本从 0.2.0 升为 0.3.0：pyproject.toml、src/yuliu/__init__.py、packaging/yuliu_macos.spec（CFBundleShortVersionString / CFBundleVersion）、README 当前版本、CHANGELOG 同步；`python -m yuliu --version` 输出 `yuliu 0.3.0`。所有离屏截图重新渲染（页脚 v0.3.0）。
- 全量 pytest：**70 passed**（8.17 秒；版本升级不改逻辑）。修复截图渲染器的 DummyModelApp 缺失 model_download_target，重新生成 home / home-listening / models / settings / models-asr / models-llm / overlay-states。
- 本地 v0.3.0 构建（PyInstaller 6.22.3，Windows）：`dist/Yuliu/Yuliu.exe` 约 193 MB；`dist/YuliuPortable.exe` 73.7 MB。独立 YULIU_HOME、Qt offscreen、禁用热键/托盘的冒烟日志显示 `app_start version=0.3.0`、`task_finished key=start_llm:1 ok=True`、`task_finished key=load_asr ok=True`；portable 约 4.2 秒就绪（首次解压后）。测试只清理本轮新起 llama-server / portable 进程。
- GitHub：仓库 Keye3Tuido/yuliu，此前没有 tag 或 release。release commit `92d5027` 打 annotated tag `v0.3.0` 并推送；release run 51831693315 的 Windows job success（18:50:36 UTC），其 artifact `Yuliu-Windows-x64.exe` 为 78,374,244 字节、SHA-256 `9D3D76C49CF17EB5482F1E724AF7EC96A089D1D398EA4EA7DFE4127D93CEA9F6`。
- macOS runner：`macos-14` 立即报 “configuration macos-14-arm64-us-default is not supported”（macOS 14 runner 镜像退役）；改 `macos-latest` 后未获分配，改 `macos-15` 后从 18:48:18 UTC 排队到 19:03:19 UTC 被取消（15 分钟上限）。`release job` 因此被 skipped；Windows CI job success，macOS CI job 也未执行。GitHub status 当时显示 Actions operational，没有查到公开事故。
- 因 release job 无法运行，使用已授权 GitHub API 手动创建并发布 Release `v0.3.0`（id 497624261，非 draft/pre，`/releases/latest` 返回 v0.3.0），附上上述 Actions Windows artifact 与 SHA-256 文本；Release notes 写明 macOS 未附的原因与重跑入口。HEAD 下载链接返回 200 / Content-Length 78374244，SHA-256 文本与本地文件一致。
- 失败原因：上述 Windows CI 与 release workflow（run 51831688028 / 51831693315）均因 macOS job 被取消而 overall failure；更早的 4 个 run 是修正 runner 标签/重推 tag 时被替代的 cancelled 记录。为停止 macOS runner 分配失败拖累每次 push/tag：CI 默认只跑 windows-latest，workflow_dispatch 勾 `run_macos` 才跑 macos-15；release job 只依赖 windows，macOS 构建由仓库 Actions 变量 `ENABLE_MACOS=true` 或 workflow_dispatch 的 `build_macos` 开启，成功时 attach-macos 自动把 zip 加入同一 Release。v0.3.0 原 tag 不移动；新配置从后续 push/tag 生效，下次 CI 验证。

## 15. Windows 非管理员热键与停止后继续纠错（2026-12-26）

- **测试**：在项目声明依赖环境中运行完整 `python -m pytest -o addopts='' tests -q`（Windows，Qt offscreen）为 **115 passed, 5 skipped**，约 31.5 秒；其中与本改动直接相关的 7 个测试文件此前为 59 passed, 1 skipped。
- **新增回归**：`tests/test_controller.py` 增加两项：① 长按 F8 停止后、最终 ASR 到达前用户继续输入并触发活动信号，`FINALIZING` 不中止，模型释放后显示“在做”，已输入的新内容保持原样；② 停止后焦点离开，最终修正同样完成、预览更新且原输入框不再接收退格。`tests/test_windows_hotkeys.py` 新增六项：切换键带 `MOD_NOREPEAT` 而长按键不带；系统重复延迟/周期换算；普通窗口用键状态结束长按；UIPI 下用重复心跳加静默结束；pynput 提前释放后忽略迟到的重复消息；原生热键启用时 pynput 回调不会重复发动作。
- **原生 API 探针**（未占用默认热键；临时注册 `Ctrl+Alt+F23` / `F24`）：消息线程成功启动并注册，停止后同一组合可再次注册；向线程投递 `WM_HOTKEY` 并泵 Qt 事件后收到 `toggle`、`hold_start`；模拟重复心跳期间保持按住，停止心跳超过静默阈值后收到 `hold_release`。在非受限会话中用 `SendInput` 合成 F24 按下/松开，实际收到 `hold_start`、`hold_release`；合成 Ctrl+Alt+F23 后收到 `toggle`，结束后注册已释放。探针还验证了线程计时器必须经 `DispatchMessageW` 派发回调。脚本和临时依赖未纳入仓库。
- **未验证范围**：探针使用合成按键，未完成真实物理按键、普通中等完整性账户与提升权限窗口的实机验收；macOS 原生行为没有实机复测。Windows UIPI 仍阻止普通权限进程向提升权限窗口注入 SendInput 字符，这是系统安全边界。
- **文档**：同步更新 README、SECURITY、产品决定 D20/D21、架构第 15 节与项目审查的后续处理说明。

## 16. Windows 管理员权限检查（2026-12-26）

- **全量 pytest**：**121 passed, 5 skipped**（约 29 秒，Windows，Qt offscreen）。新增 `tests/test_windows_permissions.py` 六项：当前进程令牌检测的已提权、未提权、查询失败保底；未提权时应用仍启动快捷键并给出管理员建议、且不重复弹通知；已提权时不显示建议；权限摘要的提示显隐；诊断文本输出普通权限与管理员状态。
- **真实检查**：当前测试会话的令牌为 High integrity，`WindowsInput.is_elevated()` 返回 `True`，与 `whoami /groups` 一致；`python -m yuliu --diagnose` 输出“Windows 运行权限: 管理员（已提权）”。未在标准权限的独立交互式会话中实机复核普通权限分支，该分支由 mock 的令牌检测结果覆盖。
- **实现**：`WindowsInput.is_elevated()` 读取 `TokenElevation`；未提权时把建议作为常驻文字显示在首页与设置页，并在首次发现时显示警告通知；建议只影响提示，不阻止启动、不停止全局快捷键，也不覆盖现有权限失败状态。
- **cleararch**：此前服务断开的原因是 Node 版 cleararch 0.5.1 缺少 Python MCP SDK 依赖（`cleararch mcp needs the MCP SDK`）。安装 `cleararch[mcp]==0.5.1` 后手动 stdio 握手成功，再通过 DSH 插件管理停用并启用该 server row 重连；`arch_context` / `arch_check` 在当前会话可用。

## 17. 开启/关闭（toggle）模式停止后继续纠错（2026-12-26）

- **覆盖范围**：确认 `request_toggle()` 与 `request_hold_stop()` 都进入同一个 `_request_stop()` → `FINALIZING` 路径；本地最终修正的继续、写入冻结和预览更新不依赖触发方式。此前用户活动场景的回归只显式启动 `hold`，本轮把它参数化到 `hold` 与 `toggle` 两种方式，并新增从实际 `HotkeyManager` 切换键按序按下/松开进入停止的测试（同时覆盖 pynput 回退和 Windows 原生热键激活路径）。
- **全量 pytest**：**147 passed, 5 skipped**（约 29.6 秒，Windows，Qt offscreen）。
- **测试隔离**：运行中的语流会占用 `F8`；`test_windows_registered_hotkey_is_reported_as_conflict` 只验证切换键注册占用，后续断言改用 `hold_enabled=False`，避免把另一个进程正常持有的长按键误判成测试失败。
- **说明**：该轮没有修改 `controller.py` 的停止收尾实现；0.4.0 已包含共享的收尾路径，本轮补的是明确覆盖 toggle 模式的回归测试与文档。

## 18. Windows 管理员权限开机自启（2026-12-29）

- **背景**：0.4.10 的 Windows 开机自启只写当前用户 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`。如果 exe 被设置了“以管理员身份运行此程序”的兼容性标记，登录时 Run 项由普通权限拉起会触发 UAC；无人确认时进程创建失败（Shell-Core 9707/9708 以 PID 0 结束，应用日志没有 `app_start`）。本机实测该标记是重启后语流未自动启动的直接原因。
- **实现**：`WindowsAutostart` 在进程已提权时用 `schtasks.exe` 创建/刷新当前用户登录计划任务 `Yuliu Autostart`（登录触发器、延迟 `PT10S`、`InteractiveToken`、`HighestAvailable`、`--background`、忽略电池限制、无执行时限、失败重启 2 次），并清理旧 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `Yuliu` 值；未提权时仍写该 Run 值作为回退。取消勾选会删除任务和 Run 值。设置页说明补充：管理员模式下登录自启不弹 UAC。
- **专项测试**：`tests/test_autostart.py` 6 项通过，覆盖任务 XML 的登录触发器/最高权限/`--background`、普通权限写 Run 项、已有管理员任务时不重复写 Run 项；管理员令牌下真实创建并删除临时任务 `YuliuTests Autostart <uuid>`，同时验证旧 Run 值被清理。全量 pytest：**370 passed, 14 skipped, 1 failed**（失败项为 `tests/test_instance.py::test_second_launcher_restores_running_window_and_allows_restart` 的 PID 断言；本机 `.venv` 的 `python.exe` 是 Python Launcher 重定向器，`Popen` 拿到外层 PID 而脚本内 `os.getpid()` 是子进程，属环境问题，与本次改动无关）。
- **真实安装验证**：本地构建的 `Yuliu-Windows-x64.exe`（0.4.10，964,002,072 字节）通过内嵌模型 SHA-256 校验后替换安装，旧包备份为 `Yuliu-Windows-x64.exe.before-autostart-fix.bak`。开启配置后由计划任务启动，日志出现 `windows_elevation elevated=True`、`started_hidden_in_background`，进程令牌 `token_elevated=1`；新代码自动把任务描述刷新为“登录后以管理员权限后台启动语流”，主体为 `InteractiveToken` + `HighestAvailable`，旧 Run 值不存在，配置 `autostart=true`。另验证了删除运行中的任务不会结束当前语流进程、`schtasks /Create /F` 可覆盖正在运行的任务。真实“注销→重新登录”仍待人工确认。
- **cleararch**：`arch_check` 无阻塞或复核项；CMP-01 结论记录在 `.cleararch/decisions.jsonl`。

## 19. 麦克风设备变动自动刷新列表（2026-12-29）

- **背景**：此前设备列表只在应用启动、保存设置、手动点击“刷新设备”和语流启动失败时重扫；打开设置页后插拔麦克风不会自动反映到列表。
- **实现**：新增 `src/yuliu/device_monitor.py` 的 `AudioDeviceMonitor`，订阅 `PySide6.QtMultimedia.QMediaDevices.audioInputsChanged`（Windows/macOS 的 OS 设备变更通知），400 ms 去抖后发出 `changed`。`app.py` 收到后：控制器不在 `idle`（录音中）则挂起，等控制器回到 `idle` 再调用 `refresh_input_devices()`；`_refresh_devices(skip_unchanged=True)` 按设备列表与当前所选麦克风组成的快照去重，未变化时不重建设置页下拉框。设置页麦克风提示同步说明自动刷新。QtMultimedia 不可用时 `available=False`，保留原有手动刷新与失败重扫路径。
- **自动化测试**：新增 `tests/test_device_monitor.py` 7 项，覆盖事件去抖合并为一次 `changed`、无通知信号时保持未启用、设备列表未变化不重建 UI、仅选择变化会刷新、录音中挂起并在待命后刷新、控制器回到 `idle` 触发挂起刷新。相关套件 `test_device_monitor.py + test_audio.py + test_controller.py + test_widgets.py`：**94 passed, 3 skipped**；全量 pytest：**377 passed, 14 skipped, 1 failed**（仍为此前 `test_instance.py` 的本机 Python Launcher PID 环境问题，与本次改动无关）。
- **真实环境验证**：Qt 环境下 `AudioDeviceMonitor().available == True` 且能枚举 2 个输入；本地构建的 `Yuliu-Windows-x64.exe`（974,212,511 字节）包含 `Qt6Multimedia.dll`、`QtMultimedia.pyd` 与 `ffmpegmediaplugin.dll` / `windowsmediaplugin.dll`，内嵌模型 SHA-256 校验通过；安装后日志确认 `device_monitor available=True`、`windows_elevation elevated=True`、`started_hidden_in_background`。物理 USB 麦克风插拔未在本环境自动执行，需在真实设备上人工确认系统通知链路。
- **macOS 支持**：同一套 `QMediaDevices.audioInputsChanged`（CoreAudio OS 通知）+ PortAudio 重扫路径适用于 macOS；`packaging/yuliu_macos.spec` 与 Windows spec 都显式声明 `PySide6.QtMultimedia` hidden import，PyInstaller 的 QtMultimedia hook 会收集 `Qt6Multimedia` 与 `multimedia` 插件。macOS 真机验证结果见第 20 节，验收项见 `docs/04-macos-checklist.md` 第 8 节。
- **cleararch**：`arch_check` 无阻塞或复核项；CMP-01 结论记录在 `.cleararch/decisions.jsonl`。

## 20. macOS 真机验证（2026-12-29）

- **环境与构建**：Apple Silicon Mac，Python 3.12.13、PySide6 6.12.1（QtMultimedia FFmpeg 9.0.2）。从 `5a86d13` 运行源码，并用 `packaging/yuliu_macos.spec` 在临时目录重新构建 `Yuliu.app`（版本号推进前为 0.4.10）。源码版与打包版日志均出现 `device_monitor available=True`；模型准备、本地 Qwen 服务与 ASR 加载成功。
- **全量测试**：`381 passed, 11 skipped`；跳过项全部为 Windows 专属（计划任务、注册表、RegisterHotKey、原生 Windows 输入等）。`tests/test_autostart.py` + `tests/test_device_monitor.py`：`9 passed, 4 skipped`。
- **设备热插拔实测**：为保持静音且不动用户的蓝牙设备，未插拔物理 USB/蓝牙麦克风，而是通过 CoreAudio 临时创建聚合输入设备 `Yuliu Hotplug Test`（子设备为内置麦克风，不改变默认输入、不播放或录音），随后销毁。源码版与打包版在**未点击“刷新设备”**的情况下，设备下拉框均自动出现该设备，销毁后自动移除并恢复原有 3 个设备；观测到创建后约 2.0 秒、销毁后约 1.4 秒内更新（含等待与界面读取耗时），系统输入设备与默认设备均恢复原状。
- **打包内容**：临时构建的 `Yuliu.app` 包含 `QtMultimedia.framework`、`PySide6.QtMultimedia`、`libdarwinmediaplugin.dylib` 与 `libffmpegmediaplugin.dylib`；`codesign --verify --deep --strict` 通过；`scripts/bundle_models.py --verify` 通过；启动打包版后复测设备自动刷新正常。
- **开机自启（`3cefb2e`）**：实际改动只在 Windows 分支；macOS `MacAutostart` 与 LaunchAgent 逻辑未变。本机 `io.yuliu.app.autostart` 已加载，`ProgramArguments` 含 `--background`、`RunAtLoad=true`；验证后恢复指向 `/Applications/Yuliu.app`。未执行真实注销再登录。
- **未实测**：真实 USB/蓝牙麦克风插拔、录音过程中的麦克风拔除（挂起与回到待命后刷新由单元测试覆盖）、真实听写（静音环境，不发声）。验证结束后已退出验证实例、恢复原安装版后台运行并删除临时构建，仓库无残留改动。
