# 打包、一键启动与后台运行

## 一键启动（源码）

- **Windows**：双击仓库根目录 `Yuliu.cmd`。首次自动创建 `.venv` 并安装依赖；之后用 venv 的 `pythonw.exe -m yuliu` 启动，不保留控制台窗口。`YULIU_LAUNCHER_CONSOLE=1` 可强制使用有控制台的 python.exe（诊断用），`cmd /c "set YULIU_LAUNCHER_CONSOLE=1&& Yuliu.cmd --version"` 应输出 `yuliu 0.3.0`。
- **macOS**：双击 `Yuliu.command`（Git 索引保留了 100755 可执行位）。首次自动安装依赖；它会打开终端并 `exec` 到桌面应用。发布包的 `Yuliu.app` 是更接近普通桌面应用的入口。
- **后台**：`python -m yuliu --background` 启动后不显示主窗口，驻留托盘（Windows）/ 菜单栏（macOS）；没有托盘时退回显示窗口，避免假后台。
- **自启**：设置 → “启动与后台”可勾选开机自启，默认关闭。Windows 写 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `Yuliu` 值，macOS 写 `~/Library/LaunchAgents/io.yuliu.app.autostart.plist` 并调用 `launchctl bootstrap`；命令来自当前运行时，带 `--background`。无需管理员权限。关闭主窗口是否继续后台运行由“关闭主窗口后继续在后台运行”复选框决定（有托盘时默认开启）。

## Windows（v0.3 已本地重建并冒烟）

    .\.venv\Scripts\python.exe -m pip install pyinstaller
    .\.venv\Scripts\pyinstaller.exe --noconfirm --clean Yuliu.spec

产物：`dist/Yuliu/Yuliu.exe`（onedir，约 193 MB；`dist/`、`build/` 被 .gitignore 忽略，不提交）。模型仍由应用内首次下载。窗口程序（console=False）不适合从命令行读输出；CLI 请运行源码 `python -m yuliu ...`。

**单文件便携版（推荐给最终用户的一键启动）**：

    .\.venv\Scripts\pyinstaller.exe --noconfirm --clean YuliuPortable.spec

生成 `dist/YuliuPortable.exe`（约 73.7 MB，PyInstaller onefile）。冒烟：在独立 YULIU_HOME、Qt offscreen、禁用热键/托盘下启动，约 4.5 秒内日志出现 `app_start version=0.3.0`、`task_finished key=load_asr ok=True` 与 `task_finished key=start_llm:1 ok=True`。单文件首次启动需先解压到临时目录，所以比 onedir 启动略慢；日志、模型与设置仍存用户数据目录。发布工作流已改用这个单文件产物作为 Windows 下载。

打包验证方式：设置 Qt offscreen、禁用热键与托盘、独立 YULIU_HOME，在后台启动 `dist/Yuliu/Yuliu.exe`，检查日志确认 ASR 与本地 Qwen 服务装载。没有用该包做真实桌面前台操作。强制结束父进程可能留下只监听回环的 llama-server，正常“退出语流”会在 cleanup 停止它。

## macOS .app（已写导入与 CI 路径，未真机验证）

    python3 -m venv .venv && source .venv/bin/activate
    python -m pip install -e '.[dev]'
    python -m PyInstaller --noconfirm --clean packaging/yuliu_macos.spec

`packaging/yuliu_macos.spec` 会生成 `dist/Yuliu.app`：Info.plist 设置 `CFBundleDisplayName=语流`、`LSMinimumSystemVersion=13.0`、`LSUIElement=true`（菜单栏应用，不显示 Dock 图标）和 `NSMicrophoneUsageDescription`；图标使用 `assets/icon.icns`，收集 sherpa-onnx、sounddevice、pynput/PyObjC 等资源。它尚未在真实 macOS 运行；需要人工完成 docs/04-macos-checklist.md，再用 codesign / notarize（可选但正式发布建议）签名。

## GitHub Actions 发布

- `.github/workflows/ci.yml`：push/PR 默认只跑 windows-latest / Python 3.12 测试；macOS 测试可通过 workflow_dispatch 勾选 `run_macos` 手动触发（macos-15）。
- `.github/workflows/release.yml`：推送 `v*` 标签默认构建 Windows 单文件并创建/更新 Release（`Yuliu-Windows-x64.exe`）。macOS 作业是 opt-in：设置仓库 Actions 变量 `ENABLE_MACOS=true`，或 workflow_dispatch 勾选 `build_macos`；macOS 成功时 `attach-macos` 作业把 `Yuliu-macOS-arm64.zip` 附到同一 Release。产物未签名，macOS 包解压后可能需要在 Finder 中右键打开；正式发布请先签名/公证并附第三方许可。
- v0.3.0 实测：Windows release job success；macOS job 因 GitHub-hosted runner 未分配（macos-14 报镜像退役，macos-15 排队 15 分钟后被取消）没有产出 macOS 包，标签触发的 release job 被跳过；该版本由 API 手动发布 Release 并附 Windows artifact + SHA256。随后把 macOS 作业改为上述 opt-in，避免 runner 不可用继续拖累每次 push/tag；macOS 包待 runner 可用后手动重跑。

## 运行时与数据位置

打包应用默认使用用户数据目录的 models/（Windows `%APPDATA%\Yuliu\models`，macOS `~/Library/Application Support/Yuliu/models`）；可用 `YULIU_MODELS_DIR` 指向已有模型目录做测试。llama-server 从模型运行时目录启动，正常退出会停止它；强制结束父进程可能留下孤儿进程，应确认清理。
