# 参与贡献

语流是一个离线优先的桌面听写项目。提交之前，请先了解产品约定（[docs/00-product.md](docs/00-product.md)）与安全边界（[docs/02-architecture.md](docs/02-architecture.md)）。

## 本地开发

    python -m venv .venv
    # Windows: .\.venv\Scripts\python.exe；macOS/Linux: .venv/bin/python
    python -m pip install -e '.[dev]'
    python -m pytest -o addopts='' tests -q

模型不随仓库分发。需要真实模型测试时，按 README 的“第一次启动”通过桌面 UI 安装，或把已有模型放到 models/（可用 YULIU_MODELS_DIR 覆盖）。WAV 测试与 E2E 脚本不属于自动测试的必需部分。

## 提交要求

- 新行为要有对应测试。测试不依赖真实系统焦点、不使用会抢占前台的自动化；系统级验证请写入 docs/03-test-report.md。
- 不要把转写正文、录音、用户输入内容写进日志、错误消息或测试快照。日志只记录状态、耗时、错误类型。
- 更换模型或运行时：同时更新 src/yuliu/models.py 的版本、大小、SHA-256、许可与来源，并更新 docs/05-licenses.md。不要只改 URL。
- UI 文案与文档使用简体中文；代码标识符、注释保持清晰。项目没有自动格式化强制要求，但请保持现有风格（4 空格、类型标注、from __future__ import annotations）。
- 不要提交模型文件、缓存、下载分块、录音、venv、私钥或凭据。模型目录已加入 .gitignore。
- macOS 相关改动必须在 PR 中注明是否在真机验证；未验证只能写“已实现，未实测”，并更新 docs/04-macos-checklist.md。
- 不要直接复制 GPL 项目（如 VoiceInk）的代码到本 MIT 仓库。引用外部项目请说明来源与许可。

## 提交前检查

    python -m pytest -o addopts='' tests -q
    python -m yuliu --version
    python -m yuliu --diagnose
    git status --short

确认 git diff --cached 中没有模型、录音、日志、临时文件或秘密；保持提交范围聚焦。

## 问题与想法

创建 issue 时请附：操作系统/版本、输入法或目标应用、是否能复现、期望结果与实际结果、是否属于已列出的已知限制。请勿在 issue 中粘贴敏感转写内容。
