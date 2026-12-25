# 打包、一键启动与后台运行

## 一键启动（源码）

- **Windows**：双击仓库根目录 `Yuliu.cmd`。首次自动创建 `.venv` 并安装依赖；之后用 venv 的 `pythonw.exe -m yuliu` 启动，不保留控制台窗口。`YULIU_LAUNCHER_CONSOLE=1` 可强制使用有控制台的 python.exe（诊断用），`cmd /c "set YULIU_LAUNCHER_CONSOLE=1&& Yuliu.cmd --version"` 应输出 `yuliu 0.3.0`。
- **macOS**：双击 `Yuliu.command` 首次构建 `dist/Yuliu.app`，之后通过 Launch Services 复用该应用。源码变更后请先退出语流，执行 `.venv/bin/python -m PyInstaller --noconfirm packaging/yuliu_macos.spec` 重建。本地临时签名在重建后可能需要重新授权。请只授权语流，不要授权终端。

macOS 本机开发签名：在构建前设置 `YULIU_CODESIGN_IDENTITY` 为选定开发证书的完整名称或 SHA-1 指纹，后续更新沿用同一开发团队签名和包标识。未设置时使用临时签名。使用 `codesign --verify --deep --strict dist/Yuliu.app` 和 `codesign -d -r- dist/Yuliu.app` 核对签名和应用身份。

首次更换签名后，请在语流设置页点“重新检查”（不弹窗）。如仍未授权，点击“请求授权”，在 macOS 提示中自行选择是否打开系统设置。若旧条目已开启但无效，请完全退出语流，在“隐私与安全性 → 辅助功能”移除旧语流，重新添加当前的 `dist/Yuliu.app`，再启动语流。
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

## macOS .app（Apple Silicon）

    python3 -m venv .venv && source .venv/bin/activate
    python -m pip install -e '.[dev]'
    python -m PyInstaller --noconfirm --clean packaging/yuliu_macos.spec

`packaging/yuliu_macos.spec` 生成 `dist/Yuliu.app`，含菜单栏模式、麦克风用途说明和本地识别组件。公开构建不使用个人开发证书，采用临时签名，未经 Apple 公证。更多验收项目见 [macOS 清单](../docs/04-macos-checklist.md)。

## GitHub Actions 发布

- `.github/workflows/ci.yml`：push/PR 默认只跑 windows-latest / Python 3.12 测试；macOS 测试可通过 workflow_dispatch 勾选 `run_macos` 手动触发（macos-15）。
- 推送 `v*` 标签时，[发布工作流](../.github/workflows/release.yml) 同时构建 Windows x64 与 macOS arm64。两项成功才发布同一 Release，并附两个文件的 `SHA256SUMS.txt`。手动运行默认只构建 Windows，可勾选 `build_macos` 追加 Mac 构建；手动作业不发布。
- v0.3.0 实测：Windows release job success；macOS job 因 GitHub-hosted runner 未分配（macos-14 报镜像退役，macos-15 排队 15 分钟后被取消）没有产出 macOS 包，标签触发的 release job 被跳过；该版本由 API 手动发布 Release 并附 Windows artifact + SHA256。v0.3.1 起，若 Mac runner 不可用，先取消未完成的标签构建，再用同一提交在 Apple Silicon 主机执行 `env -u YULIU_CODESIGN_IDENTITY python -m PyInstaller --clean --noconfirm packaging/yuliu_macos.spec`、`codesign --verify --deep --strict dist/Yuliu.app` 和 `ditto -c -k --sequesterRsrc --keepParent dist/Yuliu.app dist/Yuliu-macOS-arm64.zip`。只取同一提交的 Windows 产物，校验两份文件后在同一草稿中上传双包与校验值，再公开。

## 运行时与数据位置

打包应用默认使用用户数据目录的 models/（Windows `%APPDATA%\Yuliu\models`，macOS `~/Library/Application Support/Yuliu/models`）；可用 `YULIU_MODELS_DIR` 指向已有模型目录做测试。llama-server 从模型运行时目录启动，正常退出会停止它；强制结束父进程可能留下孤儿进程，应确认清理。
