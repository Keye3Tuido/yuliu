# 语流 · Yuliu

**离线、实时、在光标处纠正的语音输入。** 说到，字就到。

语流是一款面向 Windows 与 macOS 的本地语音听写桌面应用。在任意可编辑输入框中停好光标，按下快捷键开始说话：识别文字会边听边写入输入框，在短语边界由离线小模型做保守纠错；输入光标旁有一个不抢焦点的动态状态 Logo，让你知道它正在听、正在收尾，还是当前不能开始。

[![应用首页](docs/assets/home.png)](docs/assets/home.png)

> **语流 0.4.0 源码 · [下载已发布版本](https://github.com/Keye3Tuido/yuliu/releases)**
> - Android 10+ ARM64：下载 Android ZIP 并解压安装 APK，0.4.0 内置两款语音识别模型和一款文字修正模型，详见 [Android 使用说明](android/README.md)。
> - Windows x64：`Yuliu-Windows-x64.exe`。Apple Silicon Mac：`Yuliu-macOS-arm64.zip`，解压后将 `Yuliu.app` 移入“应用程序”。模型需另行下载。
> - 0.4.0：内置模型卡片列出来源与语言范围，可配置说明和整理模板。第三方服务与自选模型入口已隐藏。
> - 已包含 v0.2 的 Windows / macOS 一键启动脚本、可配置开机自启、关闭窗口后继续后台运行与双平台发布工作流。
> - Windows 11：流式识别、Qwen3.5 本地修正、真实 WinUI Notepad 输入与焦点检测已实测（2026-12-25）。
> - macOS：修复辅助功能授权后的崩溃、重复跳转系统设置和听写启动后误停。公开包仅作临时签名，未经 Apple 公证，系统可能阻止启动。请只给语流授予辅助功能和麦克风权限。
> - 真实模型、真实 WAV 的离线端到端结果与延迟见 [测试报告](docs/03-test-report.md)。

## 它解决什么

传统听写通常是“录完→转写→粘贴”。语流把中间过程变成直接体验：识别结果在说话过程中持续出现在当前输入框，不稳定的尾部会被后续识别修订；稳定下来的短语交给本地 AI 小模型修正，但模型永远不能阻塞原始识别，也不能随意改写。

- **只在能开始的时候开始**：需要可用麦克风、输入权限，以及当前焦点是可编辑、非密码、非只读的文本控件。门禁失败不会打开麦克风。
- **切换与按住两种方式**：Windows 默认 `Ctrl+Alt+Space` 切换，`F8` 长按说话；macOS 默认 `⌘⇧Space` 与 `F8`。在“设置 → 触发方式”中点击按钮后直接按下组合键或长按键即可重新捕获，不需要手动输入快捷键文本；录入期间会暂时停用全局热键。切换键和长按键重叠、组合键缺少修饰键、常见系统保留组合或已被其他程序注册的组合会被提示并阻止保存。Windows 的快捷键由系统 `RegisterHotKey` 分发，普通权限驻留后台时也可用；目标程序本身以管理员运行时，Windows UIPI 仍会阻止普通权限的语流向它写入文字，需让目标程序以普通权限运行或让两者以相同权限运行。
- **实时原地写入**：每个识别变化都会最小差异更新本次会话写入的文本，只退格本会话写入的字符，不碰你原有的内容。
- **语音和文字分开处理**：默认 X-ASR 识别普通话和英语。Qwen3.5-0.8B（4 位量化）能整理中、英、日、韩等多语言文字，但不能补回识别器没听懂的语音。
- **逐卡配置**：在「模型与修正」打开识别或纠错模型窗口，点卡片的「配置」。来源单独显示；每张卡可写 500 字描述，修正卡还可选整理模板。描述不会发给模型。
- **整理模板**：开启语音修正后，「原样输出」不附加整理要求，仍做基础纠错；如需直接使用识别原文，请关闭修正。「精简口语」去掉无意义的口头词，保留表示先后、转折和因果的词。「翻译」可选择或手填目标语言，默认中文。「自定义」可填写最多 1000 字的多语言指令，例如“删除重复语气词，保留产品名和日期”。点「恢复默认提示词」切回「精简口语」。
- **收尾与回退**：除基础纠错外，整理和翻译都在一段听写结束后处理一次。自定义整理要求保留原语言；需要跨语言时选「翻译」。失败、超时或未通过检查时沿用识别原文。翻译可能漏掉含义，请核对人名、日期和否定。
- **光标旁的动态 Logo**：独立、点击穿透、不抢焦点的迷你状态胶囊（164×38 逻辑像素）；空闲隐藏，聆听时声波随电平跳动，收尾时显示旋转弧，拒绝开始时短暂说明原因。
- **离线与隐私**：默认只使用本机模型，不上传音频/文字、无账号、无遥测、不保存录音或历史。正式安装版默认联网检查 GitHub 并下载更新，可在设置关闭；不上传录音、听写或模型。模型下载是显式动作；默认本地模型安装完成后断网可用。
- **一键启动、后台与自启**：Windows 双击 [Yuliu.cmd](Yuliu.cmd)，macOS 双击 [Yuliu.command](Yuliu.command)；登录自启是可选项，默认关闭，启动时用 `--background` 只驻留托盘 / 菜单栏。

## 桌面软件更新

从 0.4.0 起，桌面更新器按本机平台和架构读取 GitHub 正式发布中的版本清单。只有本平台版本提高才更新；清单缺失、校验失败或架构不匹配时不安装。

v0.3.1 还没有更新器，需要从 GitHub 手动安装一次带更新器的版本。正式版启动约 6 秒后和每 24 小时检查 GitHub Releases；在“设置 → 软件更新”可关闭自动下载并保存，或主动检查。只使用正式版，校验 GitHub 提供的 SHA-256 和发布清单。下载完成后点“重启并更新”，听写、收尾和模型安装过程中不重启。源码运行只打开发布页。

- **Mac（Apple Silicon）**：免费临时签名，未经 Apple 公证。把 Yuliu.app 移到可写的固定位置使用，不要同时运行不同副本。原来有辅助功能授权时，可在更新确认中勾选“辅助功能失效时，清理语流旧授权并重新请求”。若旧授权仍可用则跳过；若已失效，程序只请求系统清理本应用的辅助功能记录并重新请求授权。出现提示时由你确认，返回后自动复查。系统若拒绝按应用清理，仍可能需要手动处理旧条目。手动覆盖安装后，可在“设置”中点“修复旧授权”。麦克风授权单独管理。系统可能限制临时签名应用的启动或权限迁移。
- **Windows x64**：保留 EXE 原文件名和位置，退出后等待程序解除占用，再替换并启动。请将单文件版放在有写入权限的本地文件夹。安装失败时保留旧程序或备份；配置、听写模型和自启路径不变。

## Android

使用与安装见 [Android 说明](android/README.md)。后续每批正式发布都须提供 macOS、Windows、Android 三个平台的安装包，各平台独立维护版本号。参见[三平台联合发布手册](docs/07-release.md)及 [Android 签名与验收](android/RELEASE.md)。

## 快速开始（从源码）

要求 Python 3.10+。本机在 Windows 11 + Python 3.14.11 上验证；如果某个平台暂时没有对应的原生 wheel，请使用 Python 3.12 或 3.13。

Windows PowerShell：

    git clone <你的仓库地址> yuliu
    cd yuliu
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -e .
    .\.venv\Scripts\python.exe -m yuliu

macOS（还需 Xcode Command Line Tools；首次录音/控制其他应用时需要辅助功能与麦克风权限）：

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -e .
    python -m yuliu

### 一键启动（推荐）

- **Windows**：双击仓库根目录的 `Yuliu.cmd`。若 `.venv` 不存在，它会自动创建环境、安装依赖并启动；之后直接一键启动，不弹出控制台。
- **macOS**：双击 `Yuliu.command`，首次会构建并打开 `dist/Yuliu.app`。以后可直接双击应用。辅助功能和麦克风只需授权给“语流”（Yuliu），无需授权终端、Python 或编辑器。
- 想从命令行以后台方式启动：`python -m yuliu --background`；没有系统托盘时会退回显示窗口，避免“启动了但看不见”。

### 第一次启动

模型文件有数百 MB，不放在 Git 仓库里。启动后打开“模型与修正”：

1. 点击 **下载识别模型**（X-ASR 480 ms 中英流式，约 161 MB）。
2. 点击 **安装本地修正组件**（Qwen3.5 0.8B GGUF 约 553 MB + llama.cpp 运行时约 27 MB）。
3. 两个状态都显示“已就绪”后即可使用。使用默认本地模型时，之后可断网；本机识别和修正不需要网络。如需完全离线，请在设置中关闭自动更新并保存。

模型下载支持 Range 分块、断点续传、SHA-256 校验。模型与运行时目录默认在用户数据目录，可用 `YULIU_MODELS_DIR` 覆盖；应用不会把模型加入 Git。

### 模型窗口与卡片

在「模型与修正」中，打开识别或本地纠错窗口查看模型来源、语言和安装状态。内置模型下载会按固定 SHA-256 校验。旧版的自选模型、下载地址和服务卡不再显示，也不会在后台继续执行听写或修正。

桌面默认 X-ASR 负责中英实时识别，Qwen 负责整理文字。Android 还可选 SenseVoiceSmall 或同时启用两张识别卡，详见 [Android 听写与模型选择](android/README.md)。

## 使用

1. 在任意可编辑输入框中定位光标（如编辑器、邮件正文、聊天输入框、浏览器输入框）。
2. 按 `Ctrl+Alt+Space` 开始（macOS 为 `⌘⇧Space`），或按住 `F8`。
3. 说话。文字边识别边进入输入框，光标旁出现动态状态胶囊。稳定短语经过本地 AI 修正时会有一个小星芒，不会打断聆听。
4. 再按一次切换键或松开 `F8` 结束。停止后会继续排空剩余尾音、等待最终识别和最后的本地修正完成；等“正在收尾”结束、文字留在输入框中。收尾时再次按切换键只会提示正在收尾，不会跳过剩余处理。

**安全停止**：聆听时出现手动键盘/鼠标操作、焦点从输入框移走、目标窗口变化或退格超限，会立即停止继续写入并保留已经写入的文字。停止后仍会完成已入队的音频和本地修正；若收尾期间继续按键、点击或焦点离开，语流会停止改写输入框以保护新内容，但不会取消本地修正，结果仍会更新到主窗口的“上次听写”预览，可复制。密码/安全输入框、只读控件与不可编辑焦点不会开始。详细规则见 [架构与安全边界](docs/02-architecture.md)。

短按停止后，已入队的音频和未被模型吐出的句尾仍会处理：第一次停止后不再接受新音频，但 ASR worker 会继续读完已入队音频，并通过 1.5 秒的尾静音排空模型帧，期间会把补出的新文字作为部分结果写入输入框。最终 ASR 等待预算为 4.0 秒，随后等待最终修正完成。

### 快捷键冲突检测

- 切换快捷键与长按键相同或重叠（例如切换键包含 F8、长按键也是 F8；或长按键是切换组合中的修饰键）会被拒绝。
- 没有修饰键的普通键/空格/回车等会和正常打字抢占，保存时会提示改用 F 键或加修饰键。
- 常见系统保留组合（如 Alt+Tab、Alt+F4）和 Windows 上含 Win 键的组合会提示；Windows 还会调用 `RegisterHotKey` 短暂探测，若返回“已被注册”就阻止保存。
- macOS 只检查内置的常见保留组合，不做系统注册探测，全局热键只监听、不拦截按键，按下的组合仍可能被前台应用收到；请避开前台应用的快捷键。Windows 的探测无法发现其他程序用低层键盘钩子监听的组合；语流在 Windows 上使用系统 `RegisterHotKey`，会消费自己绑定的切换键和长按键，前台应用不会再收到这些按键。

### 开机自启与后台运行

在“设置 → 启动与后台”中：

- **开机时自动启动语流（后台运行）**：默认关闭，仅在你勾选并保存后启用。Windows 写入当前用户的 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`，macOS 安装 `~/Library/LaunchAgents/io.yuliu.app.autostart.plist`；不需要管理员权限。
- 登录自启使用 `--background` 启动：主窗口不出现，应用留在系统托盘 / macOS 菜单栏，热键仍可用。
- **关闭主窗口后继续在后台运行**：默认开启（有托盘时）。取消勾选并保存后，关闭主窗口会退出应用并停止热键；“退出语流”托盘菜单始终可用。
- 每次启动时若已开启自启，会按当前安装位置重写启动项，避免移动应用后仍指向旧路径。源码运行与打包程序使用各自的当前可执行路径。

### 悬浮状态 Logo

![悬浮状态胶囊](docs/assets/overlay-states.png)

## 为什么不是又一个“录完再粘贴”的听写器

同类开源项目（Handy、VoiceInk、OpenSuperWhisper、X-ASR 团队的 Vibe XASR 等）已经把离线识别、实时预览与本地 LLM 整理推进得很远。调研结论与来源见 [docs/01-research.md](docs/01-research.md)。语流选择的侧重点是：

1. **直接更新任意应用的输入框**，而不仅仅是在自己的 HUD 显示部分结果；X-ASR 团队的 Vibe XASR Windows 预览是直接先例，本项目把“安全所有权、差异预算、失败冻结、把会话文本当作唯一可改对象”作为明确契约。
2. **中文优先的短语边界修正**：Qwen3.5 0.8B 对短片段做最小纠错；实测发现不能把上文喂给小模型，否则它会复述/拼接上文；因此这里不发送上文、只在标点边界或足够长的片段上调用，并由边界标点恢复与严格守卫兜底。
3. **可见的状态就在光标旁**，并让不能开始的原因成为简短、可理解的状态，而不是静默失败。

**关于 fork**：用户允许直接 fork 更成熟的项目。我们重新比较了 Handy（MIT）、VoiceInk（GPL-3.0）、Vibe XASR 等：Handy 的社区、模型管理与安装成熟度更高，但它的流式文本在自有 HUD 中显示、停止后粘贴，并未直接解决“在任意输入框安全原地实时写入”；VoiceInk 的 GPL 许可和 macOS 限定不适合当前目标。结论是**继续维护 MIT 的语流**，保留上游为参考，不复制其代码；详见 [ADR 0002](docs/adr/0002-fork-and-model-strategy.md)。

**关于模型大小**：也在同一台机器上实测了 Qwen3.5 2B Q4（1,332 MiB）、Qwen3.5 0.8B Q8（797 MiB）和 X-ASR 960 ms（同约 161 MiB，首个部分结果晚约 0.5 秒）。2B 在 18 个固定片段上没有超过 0.8B，还更慢；960 ms 需要更长尾静音且 CER 没有优于 480 ms。于是保留 **X-ASR 480 ms int8 + Qwen3.5 0.8B Q4_K_M**（合计约 714 MiB），改为更清晰的校对提示后，0.8B Q4 的错字修正从 5/8 提升到 6/8，9 个无错样例未见误改。完整数据与限制见 [ADR 0003](docs/adr/0003-model-upgrade-recheck.md)。

## 实测数据（本机，摘要）

- X-ASR 480 ms int8：9.1 s 中文 TTS 离线处理 0.366 s（RTF 0.0403）；实时喂入时首个部分结果约在 1.52 s，之后约每 0.5 s 更新一次；最后一块音频结束到最终 raw 0.019 s。
- 真实模型、真实 WAV、按实时速度喂入的离线 E2E（输入字段为内存假实现，不抢前台）：
  - “我们明天上午十点在会议室讨论这个项目。请把第三季度的预算发给小王”（停止到空闲 304 ms，含最终模型修正）。
  - “请把今天的 meeting notes 发到我的邮箱。下周一我们再 review 一下。”（英文术语保留；停止到空闲 179 ms）。
  - “今天天气不错。我们下午去公园散步吧。记得带上水和雨伞。”（停止到空闲 263 ms；3 次修正请求中 1 次被守卫拒绝并保留原文）。
- Qwen3.5 0.8B 修正常见延迟约 0.15–0.40 s；被差异守卫拒绝的修正保留原文，不阻塞上屏。
- 自动化测试 **70 项**通过（Windows，约 8 秒）；另完成快捷键捕获与冲突、停止后尾音排空、默认 URL 免输入配置、自定义 URL 下载、服务地址与本地路径切换的离屏/回环验证；详见 [测试报告](docs/03-test-report.md)。

这些是本机实测，不是跨平台 SLA。macOS 真机、浏览器/Electron 输入框、低端 CPU、蓝牙麦克风等仍需验证。

## 架构速览

    pynput 全局快捷键 ──┐
    PortAudio 100 ms 块 ─> ASR worker（sherpa-onnx 在线 Zipformer）
                             │ raw 实时变化
                             ▼
                    TranscriptState（稳定前缀 / 尾部）
                       │ 原文立刻最小差异上屏     │ 稳定短语异步修正
                       ▼                         ▼
                Windows SendInput / macOS CGEvent   llama-server（127.0.0.1，随机端口 + API key）
                       │                         Qwen3.5 0.8B GGUF，仅本机
                       ▼
                当前输入框 + 光标旁 FloatingOverlay

- 主线程是 Qt 状态机和输入注入；音频回调和 ASR worker 不碰 UI；修正用线程池，llama-server 是隔离的本地子进程。
- 每次只提交一个修正请求；过期结果按 generation/范围丢弃。非最终请求优先吸附到最后一个短语标点，无标点时至少 24 个非空格字符；最终化时处理剩余尾部。
- 日志只写状态/耗时/错误类型，不写转写正文；loopback 服务使用随机 API key、CORS 限定 localhost、关闭 Web UI 与日志。
- 完整细节：[架构与安全边界](docs/02-architecture.md)。

## 命令行

    # 只读诊断：模型是否齐、权限、设备（不启动 GUI，不读取正文）
    python -m yuliu --diagnose

    # 列出输入设备
    python -m yuliu --list-devices

    # 离屏转写/基准（需要已安装 ASR 模型）
    python -m yuliu --transcribe sample.wav
    python -m yuliu --benchmark sample.wav --realtime

    # 无参数启动桌面应用；--background 只驻留托盘/菜单栏
    python -m yuliu
    python -m yuliu --background

## Windows 本地构建记录（v0.3.0）

仓库的 [Yuliu.spec](Yuliu.spec) 已用 PyInstaller 6.22.3 重建为 v0.3.0：执行 `pyinstaller --noconfirm --clean Yuliu.spec` 后得到 `dist/Yuliu/Yuliu.exe`（onedir 约 193 MB，输出目录被 .gitignore 忽略）。在 Qt 离屏、禁用热键/托盘的条件下启动该 exe，日志确认 `app_start version=0.2.0`、ASR 与本地 Qwen 修正服务均成功载入。模型不随包提供，仍由应用内首次下载。macOS 的 [.app spec](packaging/yuliu_macos.spec) 与 Info.plist 注意事项见 [packaging/README.md](packaging/README.md)，GitHub Actions 发布工作流见 [.github/workflows/release.yml](.github/workflows/release.yml)；macOS 的公开构建不使用个人开发证书。

**单文件便携版**：`pyinstaller --noconfirm --clean YuliuPortable.spec` 生成 `dist/YuliuPortable.exe`（73.7 MB，onedir 之外的单文件选择）。本机用 Qt 离屏、禁用热键/托盘的独立账户目录实测：约 4.5 秒后日志出现 `app_start version=0.3.0`，ASR 与本地 Qwen 修正服务均启动成功。双击即可启动；首次仍需在界面中下载模型。

## 目录

| 路径 | 内容 |
| --- | --- |
| src/yuliu/ | 应用代码（控制器、ASR、修正、输入适配器、UI、悬浮胶囊） |
| tests/ | 70 个单元/集成测试（无需模型；本地回环用假服务） |
| scripts/ | 图标生成、文档截图渲染（隐藏窗口，不抢前台） |
| docs/ | 产品定义、开源调研、架构、测试报告、macOS 清单、许可 |
| assets/ | 应用图标源文件（PNG/ICO/ICNS） |
| models/ | 本地模型目录，**被 .gitignore 忽略，不提交** |

关键文档：[产品定义与对齐决定](docs/00-product.md) · [先行调研](docs/01-research.md) · [架构](docs/02-architecture.md) · [测试报告](docs/03-test-report.md) · [macOS 验收清单](docs/04-macos-checklist.md) · [许可](docs/05-licenses.md) · [项目审查与改进路线](docs/06-project-review.md) · [fork 与模型策略](docs/adr/0002-fork-and-model-strategy.md)

## 已知边界

- 只在已识别为可编辑的焦点启动；终端、部分 Electron 自定义编辑器、游戏/远程桌面可能被拒绝。Windows 的全局快捷键由系统分发，但普通权限的语流不能向以管理员运行的窗口注入文字（UIPI）；请让目标程序以普通权限运行，或让两者具有相同权限。语流启动时还会检查当前进程是否已提权：未提权时首页和设置页会建议在需要向管理员窗口听写时以管理员身份重新运行，`--diagnose` 同步显示 Windows 运行权限。直接注入失败会停止并保留已有文字。
- 没有“撤销整段听写”或转写历史；逐字符上屏会打断目标应用的撤销栈。首次/误识别时需要你手动修正，或等下次会话。
- 没有自动对话式润色、自定义词典、自动热插拔恢复。没有 GPU 加速；使用 CPU 推理。
- macOS 发布包仅面向 Apple Silicon；已在本机验证离线识别和模拟写入，更多场景见 [macOS 验收清单](docs/04-macos-checklist.md)。
- 模型文件不在仓库；初次下载需要网络。模型/运行时第三方许可见 [许可清单](docs/05-licenses.md)。
- 开机自启默认关闭；Windows 注册表配置已用隔离测试键验证，真实的“注销→重新登录”未在此环境执行；macOS LaunchAgent 仍需登录后验证。macOS 源码 `.command` 会打开终端窗口，发布版 `.app` 更接近普通桌面体验。

## 上传到 GitHub

仓库已在本地初始化为 Git 仓库；没有远程地址，也没有代替你 push。创建 GitHub 仓库后：

    git remote add origin https://github.com/<你的账号>/<仓库名>.git
    git push -u origin main

上传前可运行 `python -m pytest -o addopts='' tests -q` 确认测试；不要强制添加 models/ 或 .venv/。CI 配置见 .github/workflows/。

## 许可与致谢

应用代码：MIT。使用与参考的开源项目包括 **X-ASR / sherpa-onnx**（流式识别）、**Qwen3.5**（本地修正模型）、**llama.cpp**（本地运行时）、**PySide6/Qt**、**pynput**、**uiautomation** 以及 Handy、VoiceInk、OpenSuperWhisper、Vibe XASR 等先行者的公开工作。完整说明见 [许可](docs/05-licenses.md) 与 [调研](docs/01-research.md)。
