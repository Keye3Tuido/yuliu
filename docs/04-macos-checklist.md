# macOS 手工验收清单

状态：**已实现，未在 macOS 真机验收**。此清单是发布前必须由 Apple Silicon Mac 维护者执行并记录的最低门槛。未通过前不要把 macOS 构建描述为“已测试”或“已认证”。

## 1. 环境

- macOS 13+，Apple Silicon（自动运行时目标）；准备 Python 3.11–3.13，安装 Xcode Command Line Tools。
- `python3 -m venv .venv && source .venv/bin/activate`，`pip install -e '.[dev]'`。
- 运行 `python -m yuliu`。首次在“设置 → 授权并重新检查”中授予辅助功能；在首次录音时允许麦克风。
- 打包后的应用 Info.plist 需要有 `NSMicrophoneUsageDescription`；若使用辅助功能，缺失或拒绝时应在 UI 中显示原因。

## 2. 权限与快捷键

- [ ] 未授权辅助功能时：设置页显示警告；此时不会误以为已经开始听写。
- [ ] 授权后点击“重新检查”：热键监听开始；重启应用后系统仍保持授权。
- [ ] 默认 ⌘⇧Space 切换；默认 F8 长按开始/松开停止。部分 Mac 键盘 F8 媒体键可能需 fn/Fn 行为，记录实际表现并考虑改默认值。
- [ ] 冲突检测：把切换键设为 cmd+alt+space 或 alt+tab 等系统保留组合会提示并阻止保存；把长按键设为切换组合的修饰键会提示；改成有效组合后提示消失。macOS 没有系统注册探测，记录是否有其他应用抢占固定组合。
- [ ] 在设置中改热键并保存，旧热键失效、新热键生效；切换会话中按停止键总能停止。
- [ ] 在 TextEdit、Safari（input/textarea/contenteditable）、Chrome、VS Code、Notes 中分别测：光标正常时才开始；菜单/网页非编辑区域不会开始；密码框被拒绝。

## 3. 输入与光标反馈

- [ ] 文本按预期写入中文/英文/数字；候选状态更新时退格和重新输入不丢字、不吞后续字。
- [ ] 同框移动光标、选中文字、外部脚本改变选区或收尾期间切换输入框，按新段/追加继续流式输出且不错误回删；主窗口保留本段可复制结果。多光标或无法获得选区时按追加输出，不回删。
- [ ] 文字写入后悬浮胶囊跟随 caret 移动；靠近屏幕边缘时翻到上方/左侧，不超出可用区域。
- [ ] 悬浮胶囊不抢焦点、可点击穿透、不出现在 Dock/程序切换器；鼠标点击它能到后面的输入框。
- [ ] 停止、焦点切换、用户按键或点击后，胶囊在预期时刻隐藏，且不再注入字符。
- [ ] 句中断点测试：说到一半松开 F8/再按切换键，等“正在收尾”结束，应补出句尾（不能停在上一部分结果）；期间再次按切换键只提示，不跳过收尾。停止后立刻键入/点击时，目标输入框不应再被改写（保护新内容），但本地修正应继续完成并更新主窗口“上次听写”预览；如需继续原地写入，等收尾结束后再输入。
- [ ] 剪贴板内容在听写前后保持不变（主输入通道不应碰剪贴板）。

## 4. 模型组件

- [ ] 清空测试目录、断网启动，核对 X-ASR、SenseVoiceSmall、Qwen 以及运行时从包内准备，重启复用已校验文件。
- [ ] 首次默认双开，中英实时输入，粤日韩收尾复核；两卡可单选，五语单开结束后出字，重启保留选择。
- [ ] 旧服务卡不显示、不访问；模型损坏从完整包恢复，包内也损坏时显示重试提示。
- [ ] llama-server 只监听 127.0.0.1；未带 API key 的请求被拒绝；关闭应用后无残留 llama-server。
- [ ] 关闭修正不影响双开，切换识别模式不改变修正开关。
- [ ] 低端内存压力（8 GB）下首次加载与服务启动无崩溃；必要时记录可接受的延迟。

## 5. 一键启动、后台与自启（v0.2）

- [ ] 在 Finder 中双击仓库根目录 `Yuliu.command`：首次自动建 `.venv`、安装依赖并启动；后续直接启动。确认 Git 保留了可执行位（`git ls-files -s Yuliu.command` 显示 100755）。
- [ ] 运行 `Yuliu.app`（由 `packaging/yuliu_macos.spec` 构建）：应用出现菜单栏项，主窗口可打开；`LSUIElement=true` 时 Dock 不显示图标是预期行为。
- [ ] `python -m yuliu --background`（或 `.app/Contents/MacOS/Yuliu --background`）启动后没有主窗口，但菜单栏图标与快捷键可用；点击菜单栏“打开语流”可显示窗口。
- [ ] 设置 → 启动与后台：勾选“开机时自动启动语流”并保存，确认 `~/Library/LaunchAgents/io.yuliu.app.autostart.plist` 存在、`ProgramArguments` 含 `--background`、`RunAtLoad=true`；`launchctl print gui/$(id -u)/io.yuliu.app.autostart` 可找到服务。
- [ ] 注销并重新登录：应用出现在菜单栏而非打开窗口，热键可用。取消勾选并保存后 plist 被移除、服务卸载，重新登录不再启动。
- [ ] 勾选/取消“关闭主窗口后继续在后台运行”并分别测试：隐藏到菜单栏 / 关闭即退出并停止热键。托盘菜单“退出语流”始终退出。
- [ ] 开启自启后移动 `.app` 或源码目录，重启应用一次（或在设置中重新保存）确认命令刷新到新位置。
- [ ] 注意：LaunchAgent 的 `launchctl bootstrap/bootout` 分支尚未在真机执行；如果系统返回错误，设置页应回退复选框并提示。

## 6. 打包与签名

- [ ] 在 mac 上构建 .app；图标、Info.plist、sherpa-onnx/sounddevice 的原生动态库都包含且签名有效。
- [ ] `codesign --verify --deep --strict` 通过；可选的 notarize 流程完成；Gatekeeper 下首次打开可用。
- [ ] 打包应用内启动 Python 子进程 llama-server 的路径与权限正确（应用翻译、Hardened Runtime 例外如需）。
- [ ] 将实测环境、结果和未通过项写入 docs/03-test-report.md。

## 7. 已知实现细节/风险

- 焦点读取使用 ApplicationServices AXUIElement；写入使用 pynput macOS Controller（CGEventKeyboardSetUnicodeString）。
- caret 位置依赖 AXSelectedTextRange + AXBoundsForRange；取不到时会回退到控件位置/鼠标，应记录哪些应用命中哪一级回退。
- 当前 macOS 完整包面向 Apple Silicon；运行时解压后应能找到可执行的 llama-server。

## 8. 麦克风设备变动自动刷新（2026-12-29）

- [x] 启动日志出现 `device_monitor available=True`（2026-12-29，源码版与本地 PyInstaller 构建版均已确认；日志位于 `~/Library/Application Support/Yuliu/logs/yuliu.log`）。
- [ ] 保持设置页打开，接入再移除一个 USB 或蓝牙麦克风：设备下拉框应在约 1 秒内自动出现/消失该设备，无需点击“刷新设备”或重启应用。**已用临时 CoreAudio 聚合输入设备在源码版与打包版验证自动出现/移除（约 2.0 秒内出现、约 1.4 秒内消失，含界面读取耗时），物理 USB/蓝牙麦克风尚未实测。**
- [ ] 录音过程中插拔麦克风：当前听写按既有麦克风异常路径结束或收尾；回到待命后设备列表刷新为最新状态。**未实测录音中插拔；单元测试覆盖挂起与回到待命后刷新。**
- [x] 打包后的 `Yuliu.app` 内含 `Qt6Multimedia` 与 `multimedia` 插件（2026-12-29 本地构建确认：`QtMultimedia.framework`、`PySide6.QtMultimedia`、`libdarwinmediaplugin.dylib`、`libffmpegmediaplugin.dylib`）。若收不到系统通知，先确认日志中的 `device_monitor available`，并继续用“刷新设备”核对端口状态。
