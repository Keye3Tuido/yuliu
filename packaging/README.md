# 打包、一键启动与后台运行

## 一键启动（源码）

- **Windows**：双击仓库根目录 `Yuliu.cmd`。首次自动创建 `.venv` 并安装依赖；之后用 venv 的 `pythonw.exe -m yuliu` 启动，不保留控制台窗口。`YULIU_LAUNCHER_CONSOLE=1` 可强制使用有控制台的 python.exe（诊断用），`cmd /c "set YULIU_LAUNCHER_CONSOLE=1&& Yuliu.cmd --version"` 应输出 `yuliu 0.3.0`。
- **macOS**：首次双击 `Yuliu.command` 构建并启动 `dist/Yuliu.app`。以后直接打开同一应用。更新源码后请退出语流，执行 `bash packaging/macos_update.sh`。新旧包必须满足彼此的签名要求，否则保留旧版。只给语流授权，不要给终端授权。

本机开发：首次构建前可设置 `YULIU_CODESIGN_IDENTITY` 为指定开发证书的完整名称或 SHA-1 指纹。更新脚本默认匹配已装应用的原证书，找不到时停止，绝不改用临时签名。备份留在 `dist/.yuliu-backup.*/previous.bundle`。临时签名版需另行构建到新目录，首次切换到稳定签名时可能要重新授权。

免费版从 GitHub 原位升级时，如果旧版已有辅助功能权限，可在更新确认框勾选“辅助功能失效时，清理语流旧授权并重新请求”。仅当本次升级确实完成、新版静默复查仍未获授权时才执行一次。在 macOS 允许后，语流自动检查并恢复快捷键。系统可能拒绝针对单个应用重置，不能保证每个版本都能清掉旧条目。麦克风权限独立管理。

手动覆盖升级或未勾选时：旧开关已启用却无法听写，可点“设置 → 修复旧授权”。只针对 `io.yuliu.app` 的辅助功能记录。若 macOS 限制重置或未给出弹窗，仍需在系统设置确认。
- **后台**：`python -m yuliu --background` 启动后不显示主窗口，驻留托盘（Windows）/ 菜单栏（macOS）；没有托盘时退回显示窗口，避免假后台。
- **自启**：设置 → “启动与后台”可勾选开机自启，默认关闭。Windows 写 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 的 `Yuliu` 值，macOS 写 `~/Library/LaunchAgents/io.yuliu.app.autostart.plist` 并调用 `launchctl bootstrap`；命令来自当前运行时，带 `--background`。无需管理员权限。关闭主窗口是否继续后台运行由“关闭主窗口后继续在后台运行”复选框决定（有托盘时默认开启）。

## 桌面打包前准备

在目标平台安装项目开发依赖后运行 `python scripts/bundle_models.py --download`。本地已有全部文件时去掉 `--download` 只做校验。`YULIU_MODELS_DIR` 指定缓存目录，`YULIU_SENSEVOICE_DIR` 可指定已解压的 2024-07-17 五语原版目录。三个 spec 均要求七个模型文件、对应平台的 llama.cpp 归档和许可齐全，不在打包时联网。首次从源码构建 Mac 应用或运行更新脚本前也要准备资源。

## Windows

    ./.venv/Scripts/python.exe -m pip install -e ".[dev]"
    ./.venv/Scripts/python.exe scripts/bundle_models.py --download
    .\.venv\Scripts\pyinstaller.exe --noconfirm --clean Yuliu.spec

目录版入口：`dist/Yuliu/Yuliu.exe`，请保留整个目录。图形应用不附控制台，命令行诊断可运行 `python -m yuliu`。

**单文件便携版（推荐给最终用户的一键启动）**：

    .\.venv\Scripts\pyinstaller.exe --noconfirm --clean YuliuPortable.spec

单文件版使用 `python scripts/bundle_models.py --verify dist/YuliuPortable.exe` 核对内嵌资源。每次启动都要先解压临时副本；模型缓存、日志和设置在用户数据目录。

打包验证方式：设置 Qt offscreen、禁用热键与托盘、独立 YULIU_HOME，在后台启动 `dist/Yuliu/Yuliu.exe`，检查日志确认 ASR 与本地 Qwen 服务装载。没有用该包做真实桌面前台操作。强制结束父进程可能留下只监听回环的 llama-server，正常“退出语流”会在 cleanup 停止它。

## macOS .app（Apple Silicon）

    python3 -m venv .venv && source .venv/bin/activate
    python -m pip install -e '.[dev]'
    python scripts/bundle_models.py --download
    python -m PyInstaller --noconfirm --clean packaging/yuliu_macos.spec
    python scripts/bundle_models.py --verify dist/Yuliu.app

固定证书构建的 Mac 更新必须保持 `io.yuliu.app`、开发团队和签名类型稳定，建议退出后在原安装位置替换应用。用 `bash packaging/macos_update.sh --check 旧版.app 新版.app` 检查兼容性，不修改安装。身份一致不等于用户已经授权；麦克风与辅助功能分别由系统管理。

## GitHub Actions 发布

- `.github/workflows/ci.yml`：push/PR 默认只跑 windows-latest / Python 3.12 测试；macOS 测试可通过 workflow_dispatch 勾选 `run_macos` 手动触发（macos-15）。
- 双平台验证不依赖创建 Release。Windows CI 在临时路径构建 PyInstaller 单文件测试程序，实际经 PowerShell 替换、执行新版和失败还原。Apple Silicon 可运行 `python -m pytest -v tests/test_update_roundtrip.py`，使用临时签名的隔离应用，直接执行测试入口以免把副本注册到系统。测试在本地提供模拟发布响应，不接触真实授权、模型或安装目录。
- 手动运行[桌面构建工作流](../.github/workflows/release.yml)，勾选 `build_macos` 同时构建 Windows x64 与 macOS arm64。构建不自动创建 Release；等 Android 正式签名包就绪后，按[联合发布手册](../docs/07-release.md)统一发布。
- macOS 公共版在 GitHub arm64 运行器上构建，使用系统自带的临时签名，免费，不需要 Developer ID、付费公证或上传私人证书。发布前重新解压并校验标识、深度签名和版本号。
- 本机固定签名与免费公开版不可混装。固定签名更新必须双向验证；临时签名变更后可能重新授权，不承诺可继承隐私权限。请勿把个人开发证书随包分发。

## 运行时与数据位置

打包应用默认使用用户数据目录的 models/（Windows `%APPDATA%\Yuliu\models`，macOS `~/Library/Application Support/Yuliu/models`）；可用 `YULIU_MODELS_DIR` 指向已有模型目录做测试。llama-server 从模型运行时目录启动，正常退出会停止它；强制结束父进程可能留下孤儿进程，应确认清理。
