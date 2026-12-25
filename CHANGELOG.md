# 变更记录

## [0.3.0] — 2026-12-26

### 新增

- 一键启动：Windows 根目录 `Yuliu.cmd`（首次自动建 venv 并安装，之后用 pythonw 无控制台启动）与 macOS `Yuliu.command`；保留源码手动安装路径。
- 后台与自启：CLI `--background` 不显示主窗口、驻留托盘/菜单栏；设置页新增“启动与后台”：默认关闭的开机自启（Windows 当前用户 Run 键、macOS LaunchAgent）与默认开启的关闭后后台运行；失败回退并提示。
- 分发：macOS PyInstaller `.app` spec（含麦克风用途声明、LSUIElement 菜单栏模式与图标）；GitHub Actions 双平台发布工作流（tag 触发 Windows 单文件 exe 与 macOS `.app` zip 产物）；Windows onedir 与单文件便携版（`YuliuPortable.exe`，73.7 MB）已重建并做离屏冒烟。
- 决策记录：ADR 0002 比较 Handy（MIT）、VoiceInk（GPL-3.0）、Vibe XASR 与自研；决定不 fork、继续 MIT 语流，并说明 X-ASR 480 ms + Qwen3.5 0.8B + 可选外部更大本地模型的选型。
- 配置体验：设置页快捷键改为点击后按键捕获（切换键/长按键，录入期间暂停全局热键）；识别与修正均可配置下载 URL、本地模型目录/GGUF 或 OpenAI 兼容服务地址，默认 URL 预填。新增 `model_sources.py`、`asr_service.py`、`hotkey_capture.py` 及配置迁移。
- 停止收尾：修复句中断点时 0.24 秒尾静音丢字；ASR worker 以 1.5 秒尾静音分步补出尾部文字，最终 ASR 宽限改为 4.0 秒，收尾中重复按切换键只提示、不再丢弃待处理文字。
- 模型卡片双窗口：识别与本地纠错拆成两个独立窗口，每个模型/服务一张卡片；“添加卡片”默认按 URL 下载，配置可选已下载模型、下载 URL 或服务地址；所有地址预填默认且留空回退，支持设为当前、删除回应用默认、旧配置迁移与已下载模型发现。
- 快捷键冲突：新增 `hotkey_conflicts.py`，检测切换键/长按键重叠、无修饰键普通键、系统保留组合与 Windows RegisterHotKey 占用；捕获和保存时提示并阻止冲突设置；macOS 默认切换键改为 `cmd+shift+space`，避开 Finder 搜索。
- 模型切换竞态：ASR load/install 任务带配置代次 token，过期结果不再覆盖当前来源；兼容型修正服务就绪探测支持 API key 与 `/v1/models` 回退。
- 注入过滤：Windows 使用 pynput 1.8+ 回调的 injected 标志忽略自身合成键，不再用 160 ms 时间窗吞真实停止键和点击；没有标志的平台回退到原窗口。
- 项目审查：新增 [项目审查与改进路线](docs/06-project-review.md)，记录已修问题、残余风险（单实例、焦点校验窗口、热键不消费、服务伪流式等）及优先级。
- 测试：70 项；新增 Windows 隔离注册表键、macOS LaunchAgent plist、后台命令、设置页失败回滚、自定义 URL 下载、ASR 服务、快捷键捕获/冲突、停止收尾与尾音排空、模型卡片与默认/替代 URL/服务路由的验证。
- 模型复评：实测 X-ASR 960 ms、Qwen3.5 2B Q4、Qwen3.5 0.8B Q8 后，保留 480 ms + 0.8B Q4_K_M；更新校对提示，同组 18 例的错字修正从 5/8 提升到 6/8，并记录限制（ADR 0003）。
- 悬浮胶囊迷你化：236×56 → 164×38 逻辑像素；Orb 半径 17→11、字号 14→12 px、圆角 24→19、星芒与拒绝提示同步收紧；拒绝原因更短，并对超长文字做省略保护。截图已重新离屏渲染。

### 变更

- 关闭主窗口是否隐藏到托盘现在由 `continue_in_background` 决定；关闭该选项时关闭窗口会退出并停止热键。
- 版本 0.3.0（2026-12-26），首个带 GitHub Release 标签的公开版本，包含 0.2.0 开发阶段的全部内容；README、产品决策、架构、macOS 清单、测试报告与许可说明已同步。
- 发布：GitHub Release v0.3.0 已发布 `Yuliu-Windows-x64.exe` 与 SHA256；macOS arm64 包因 GitHub-hosted runner 排队超时未产出，工作流保留可重试。

## [0.1.0] — 2026-12-25

首个可运行版本。

### 新增

- 离线流式听写：X-ASR 480 ms 中英双语流式 Zipformer（int8，带标点）通过 sherpa-onnx 在本机 CPU 上运行；100 ms 麦克风块，原始结果连续上屏。
- 安全输入：启动前检查麦克风、权限、焦点可编辑性/密码/只读；只修改本次会话写入的文本，最小差异退格重打；焦点变化或用户键鼠操作立即冻结；单次退格上限 80。
- 本地 AI 修正：Qwen3.5 0.8B Instruct Q4_K_M + llama.cpp b13710；短语标点边界/最终片段触发、单请求、超时与失败降级、长度/相似度/编辑预算守卫、边界标点恢复；不发送上文。
- 光标旁动态 Logo：聆听声波、收尾旋转弧、不可编辑/密码等拒绝提示、修正通过星芒；点击穿透、不抢焦点、高 DPI 坐标映射。
- 设置与模型管理：切换/长按快捷键、麦克风选择、辅助功能权限引导（macOS）、显式模型/运行时下载、分块续传、SHA-256 校验、内置 loopback 服务生命周期。
- 桌面体验：三页主窗口、托盘（隐藏到托盘/退出）、只读诊断、离屏转写/RTF 基准 CLI。
- 文档与测试：调研、产品对齐、架构边界、41 项测试、实测报告、macOS 验收清单、许可证清单、GitHub Actions CI。
- 图标与截图生成脚本；Windows 与 macOS 的 WM/ICNS 图标。

### 已知限制

- macOS 已实现但未真机验收；Intel Mac 仅支持外部本地 LLM 服务。
- 不能识别终端/画布/部分 Electron 自定义编辑器/提权窗口中的“输入位置”。
- 不提供历史存储、自定义词典、撤销整段听写、领域模型训练或翻译。
- Windows 实际输入实测仅覆盖 WinUI Notepad；其他应用需人工确认。模型选择、延迟与质量的证据见 docs/03-test-report.md。
