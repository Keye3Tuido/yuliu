# 打包

## Windows（已在当前仓库构建并冒烟）

要求：Windows 10/11 x64、Python 3.10+（本次用 3.14.11）、已安装项目依赖与 PyInstaller。

    .\.venv\Scripts\python.exe -m pip install pyinstaller
    .\.venv\Scripts\pyinstaller.exe --noconfirm --clean Yuliu.spec

产物在 dist/Yuliu/（onedir，约 193 MB）：双击 Yuliu.exe。dist/ 与 build/ 被 .gitignore 忽略，不提交；模型也不随包提供，首次启动后在应用内下载。Yuliu.spec 是本次验证时 PyInstaller 6.22.3 生成并实际构建成功的 Windows 规格（entry 为 packaging/entry.py）。

已做的打包验证：在设置为 Qt offscreen、禁用热键与托盘、独立 YULIU_HOME 的条件下启动 dist/Yuliu/Yuliu.exe；日志中出现 task_finished key=load_asr ok=True 与 task_finished key=start_llm:1 ok=True，且进程保持运行。没有在真实桌面上启动该包进行人工操作（遵守不占前台的要求）。

注意：console=False 的窗口程序里 sys.stdout 不可用于 CLI 输出；命令行诊断请从源码运行 python -m yuliu。若要分发命令行工具，另行创建 console=True 的入口。

## macOS（尚未真机验证的构建路径）

在 Apple Silicon Mac 上：

    python3 -m venv .venv && source .venv/bin/activate
    python -m pip install -e '.[dev]' pyinstaller
    pyinstaller --noconfirm --clean --windowed --name Yuliu \
      --icon assets/icon.icns --paths src --osx-bundle-identifier io.yuliu.app \
      --collect-all sherpa_onnx --collect-all sounddevice \
      --collect-submodules pynput --collect-submodules yuliu \
      packaging/entry.py

必须在 .app 的 Info.plist 中提供 NSMicrophoneUsageDescription（以及需要的辅助功能/音频输入说明）。推荐改用提交的 .spec 的 macOS 分支或 PyInstaller 的 info_plist 配置加入该键；当前仓库的 Yuliu.spec 只按 Windows 路径验证。随后执行 codesign/notarize（可选但发布需要），并完成 docs/04-macos-checklist.md。PyObjC 的 ApplicationServices/Quartz、sounddevice 的 PortAudio、sherpa-onnx 的原生库是否完整进入 bundle 需要逐项实测。

## 运行时与数据位置

打包应用不会在 exe 旁找到源码 checkout 的 models/，因此模型默认使用数据目录下的 models/（Windows %APPDATA%\Yuliu\models，macOS ~/Library/Application Support/Yuliu/models）。可用 YULIU_MODELS_DIR 指向已有模型目录做测试。llama-server 子进程从模型运行时目录启动；正常退出会停止它，强制结束父进程可能留下一个仅本机回环、带随机 API key 的 llama-server 进程，开发测试后应确认并清理。
