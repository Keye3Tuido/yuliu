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
- [ ] 文字写入后悬浮胶囊跟随 caret 移动；靠近屏幕边缘时翻到上方/左侧，不超出可用区域。
- [ ] 悬浮胶囊不抢焦点、可点击穿透、不出现在 Dock/程序切换器；鼠标点击它能到后面的输入框。
- [ ] 停止、焦点切换、用户按键或点击后，胶囊在预期时刻隐藏，且不再注入字符。
- [ ] 句中断点测试：说到一半松开 F8/再按切换键，等“正在收尾”结束，应补出句尾（不能停在上一部分结果）；期间再次按切换键只提示，不跳过收尾。停止后立刻键入/点击时，目标输入框不应再被改写（保护新内容），但本地修正应继续完成并更新主窗口“上次听写”预览；如需继续原地写入，等收尾结束后再输入。
- [ ] 剪贴板内容在听写前后保持不变（主输入通道不应碰剪贴板）。

## 4. 模型组件

- [ ] 模型与修正页的两个入口分别打开独立窗口；窗口内默认本地模型是使用中的卡片，能添加 URL 下载卡、选已下载模型、填服务地址，设为当前/配置/删除后状态正确刷新。
- [ ] 地址输入空白时服务默认回退 http://127.0.0.1:8000/v1 / whisper-1 与 http://127.0.0.1:11434/v1 / yuliu-local；自定义 URL 和已下载模型选择可用。
- [ ] 通过“模型与修正”下载 ASR（约 161 MB）、本地修正模型（约 553 MB）和 Apple Silicon 运行时（约 17.1 MB）；验证 SHA-256 成功。
- [ ] 下载完成并重启且断网后：识别、修正、设置和重启都可用，无网络请求。
- [ ] llama-server 只监听 127.0.0.1；未带 API key 的请求被拒绝；关闭应用后无残留 llama-server。
- [ ] 修正服务地址（例如 Ollama 的 /v1）与识别服务地址（OpenAI 兼容）可用；关闭“启用本地 AI 修正”后快路径仍正常。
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
- Intel Mac 没有自动下载的 llama 运行时配置，只支持外部服务；若需要自动安装，补 Intel 资源并测试。
- 自动运行时的 tar.gz 解压后含单一 llama-b13710 顶层目录，`extract_runtime_archive()` 会搬平并设置可执行位，这里仅在 Windows 上做了解压路径单元推理，未在 mac 执行。
