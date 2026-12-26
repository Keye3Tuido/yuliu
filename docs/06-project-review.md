# 项目审查与改进路线

审查日期：2026-12-26。范围：桌面主程序（控制器、转写、快捷键、模型来源、输入后端）、测试与 CI、界面与文档。基于当前本地 main 工作区；不包含 macOS 真机验证、真实公网 ASR 服务基准或真实业务文本。

## 结论

核心链路（实时识别 → 最小差异上屏 → 本地修正 → 安全冻结）成立，默认离线路径清楚。本轮修掉了直接命中用户反馈的三个问题：句尾被截、收尾时再按切换键直接丢弃结果、快捷键冲突无法发现；另外补了 OpenAI 兼容服务的鉴权/模型列表探测。仍有两个应优先设计处理的风险：**同一窗口内的焦点变化和只读判断存在检测窗口**，以及**全局热键只监听、不消费**；另外**多个实例会同时监听全局热键**。Windows 上原来的 160 ms 注入盲窗已改用 pynput 的 injected 标志过滤（无该标志的平台仍是回退时间窗）。完成这些之前，不宜把语流描述为“任意输入框都安全”或“全局快捷键一定可靠”。

> **后续更新（2026-12-26）：** 针对随后反馈的 Windows 非管理员后台热键与停止后纠错问题，Windows 全局快捷键已改为 `RegisterHotKey` 消息线程（下文 P1 第 2 项的 Windows 部分已处理；macOS 仍是仅监听不消费），停止后的收尾阶段遇到继续输入、点击或焦点变化只冻结目标输入框写入，本地修正继续完成并更新“上次听写”预览。设计与验证记录见 [架构第 15 节](02-architecture.md#15-windows-非管理员热键与停止后继续纠错2026-12-26) 与测试报告第 15 节；单实例、macOS 真机与 UIPI 提权窗口限制仍需单独处理。

## 一、本轮已修复

| 问题 | 证据 | 本轮改动 | 验证 |
| --- | --- | --- | --- |
| 停止后句尾字丢失（直接影响用户诉求） | 旧 AsrWorker 停止后只补 0.24 s 静音。真实 480 ms 模型把 zh_daily.wav 裁掉最后 1.0 s 时，0.24 s 尾静音只到“带上水和”，1.2–1.5 s 才得到“带上水和雨伞” | `src/yuliu/asr.py` 改为 1.5 s 尾静音，按 100 ms 分步解码，先把补出的新文字作为部分结果发出，再发 final；离线 transcribe 辅助函数也复用同一 drain | 真实模型 2 个文件 × 15 个切点：1.5 s 与 2.5 s 最终文本全部一致；worker 实测约 0.27 s 完成排空；见测试报告第 12 节 |
| 收尾中再按切换键会强制跳过最终结果 | `DictationController.request_toggle` 在 FINALIZING 分支调用 `_force_finish()`，会放弃在途修正和最终 ASR | 去掉强制结束路径；重复按切换键只提示“正在完成最后的识别与修正，请稍候…”。最终 ASR 宽限从 2.2 s 改为 4.0 s | 3 项 controller 回归测试（重复停止不丢待处理、3.9 s 仍等待、最终修正在停止后应用）；真实切音频 + 双停止离屏 E2E 能补出“伞” |
| 快捷键冲突没有被检测 | 捕获按钮只验证按键格式；默认 macOS cmd+alt+space 还是 Finder 搜索快捷键 | 新增 `src/yuliu/hotkey_conflicts.py`：切换键/长按键重叠、无修饰键普通键、常见系统保留组合、Windows Win 组合和 RegisterHotKey 占用；捕获/切换长按开关/保存时提示并阻止保存；macOS 默认改为 cmd+shift+space | 3 项冲突单测（含真实 RegisterHotKey 占用）；MainWindow 离屏测试验证捕获即提示、保存被阻止、重新录入/关闭长按后清除；见测试报告第 12 节 |
| OpenAI 兼容修正服务可能永远显示未就绪 | `app._refresh_llm` 的 `check_llm_health` 没带 API key，而且只探测非标准的 `/health`；标准 OpenAI/带鉴权服务的探测失败 | 健康检查发送 `YULIU_LLM_API_KEY`，先试 `/health`，失败再试 OpenAI 标准的 `/v1/models` | 新增鉴权 + /v1/models 回退单测；未连接真实商业服务 |
| 160 ms 注入抑制窗会吞真实键鼠操作 | `_suppress_after` 在每次 `end_injection()` 后 0.16 s 忽略所有按键/点击；真实的停止快捷键和点击都可能被吞 | pynput 1.8+ 的回调带 `injected` 标志：Windows 上 `_on_press/_on_release` 按该标志过滤自身事件；真实事件不再受 160 ms 窗影响；点击不再因注入窗被忽略；没有标志的平台仍使用旧回退 | 新增 2 项热键单测：注入事件被忽略、同窗内真实 Ctrl+Alt+Space 和点击立即可用。实际 pynput 1.8.2 回调签名经离屏探测确认接收 injected 布尔值；未发真实全局键 |
| 切换识别源时旧加载任务可能覆盖新配置 | `_start_asr_load` / `load_asr` 不带配置代次；旧服务/旧本地加载完成后会无条件写入 `_asr` 与 controller，即使已经切到另一个来源 | `app.py` 增加 `_asr_token`：每次刷新来源递增，`load_asr` 与 `install_asr` 的返回值带 token；过期结果只记 `asr_load_stale` 并重试当前配置 | 离屏慢服务竞态测试：切到延迟 1.3 s 的服务后立即切回本地；旧 `ServiceAsr` 未进入 `set_asr`，最终 ready 的是 `StreamingAsr` |

## 二、仍需处理：按优先级

### P1 — 建议在下一轮解决

1. **输入门禁有竞态窗口，只读判断也偏窄。** `DictationController._on_tick` 每 80 ms 先用 `SystemInput.still_same()`；Windows 实现只比较前台窗口前缀，完整的 UIA runtime id／可编辑性／焦点检查每 4 个 tick 才执行一次（约 320 ms）。同窗内切到另一个控件，或慢速应用在两次检查间切换，可能把下一批字符发给旧控件。Windows 的密码/只读属性读取失败时默认放行（只对明确 `read_only is True` 拒绝）；macOS 的 AXUIElementIsAttributeSettable 只对 AXTextField/AXComboBox 的 False 拒绝，AXTextArea/SearchField 的只读可能漏过。**建议**：每次写入批次前校验当前控件 token，完整身份和可编辑属性未知时失败关闭；对本次写入的文本范围做所有权校验，而不仅依赖窗口前缀与光标位置。
2. **全局热键只监听，不消费。** `HotkeyManager.start` 使用 pynput 的 `keyboard.Listener`，默认 Ctrl+Alt+Space 或用户组合仍会到前台应用，可能触发其自身快捷键或输入字符。pynput 监听之外，目前没有系统级吞键。**建议**：Windows 用 `RegisterHotKey` 消息循环或底层钩子只吞绑定组合的按下/释放，macOS 用 CGEventTap 消费自己的组合，其余键原样通过；在此之前保持 README 与设置页的提醒。
3. **没有单实例保护。** `src/yuliu/__main__.py` 直接创建 `YuliuApp`，仓库没有 QLocalServer / QLockFile / 命名互斥量。启动两份源码版或两个快捷方式时，两套监听都会触发同一快捷键，可能同时注入文字；本轮冲突探测（RegisterHotKey）看不到另一个 pynput 实例。**建议**：`QLockFile` + `QLocalServer` 唤醒已有实例，第二次启动只显示已有窗口后退出；补双启动离屏测试。
4. **ASR 服务是累计上传的伪流式，长会话会二次放大。** `ServiceAsrWorker.run` 每次部分结果和最终请求都 `np.concatenate(chunks)` 把“从会话开始到现在的全部音频”重新上传；约 0.8 s 一次、单请求 1.8 s 超时。对 30–60 s 的连续说话，上传量随会话长度成平方增长；服务慢时会积压 chunk，请求失败只写未展示的 `last_error`，最终退回旧 `last_text`。**建议**：标为实验模式或实现增量/会话式流式协议，不要每次重传全量；设置会话上限并把服务失败明确显示/回退给用户。
5. **4 s 宽限仍是硬截止。** 本轮把等待从 2.2 s 提高到 4.0 s，但停止后队列积压、慢 CPU、服务 1.8 s 请求可能合计超过 4 s；到点即按当前 raw 定型，之后迟到的 final 因 generation 已增被忽略，没有缺字提示。**建议**：以 worker 完成/取消事件为主，设置可见的“仍在收尾”状态或可选继续等待；超时显示为降级而不是静默成功。
6. **macOS 只读边界与真机证据仍不足。** 除第 1 条的 settable 判断外，macOS 的 AX 权限、只读文本区、中文输入法与打包路径没有真机验收；CI 的 macOS 作业只跑 pytest 与 CLI smoke，不启动 .app（v0.3.0 Actions 实测：Windows 测试通过；macOS 作业因 GitHub-hosted runner 排队 15 分钟后取消，未执行。CI/release 的 macOS 作业已改为按需触发，待 runner 恢复后再验）。发布物未签名/公证。**建议**：修正 macOS 的全部文本角色只读判定并执行 macOS 清单、代码签名/公证；在远端 CI 真正跑通前不要把 macOS 标成已测试。

### P2 — 值得尽快修

7. **热键按下状态没有失同步恢复。** `HotkeyManager._pressed` 只靠 release 事件移除；锁屏、UAC 安全桌面、事件丢失或监听异常后可能残留修饰键，导致后续组合判定异常。建议在监听错误/恢复、应用重新获得前台时与系统按键状态对账，或设置超时清理。
8. **自定义压缩包没有解压大小上限；自定义 URL 允许明文 HTTP。** `model_sources._safe_extract` 检查了路径穿越，但没有限制解压后的总字节数／文件数（压缩炸弹可能塞满磁盘）；`validate_download_url` 同时允许 http 和 https，非回环 http 的下载或服务会明文发送音频、文字与 API key。建议给解压加配额，对非 localhost http 显式警告。
9. **音频队列无上限。** `MicrophoneCapture.audio_queue` 是 `queue.Queue()`；如果 ASR worker 长时间落后，音频块只进不出，延迟与内存都会增长。现有 PortAudio overflow 计数只统计驱动层溢出，不统计应用内积压。建议设置最大块数/秒数、丢弃策略与可见告警。
10. **错误可观测性弱。** 源码中有超过 50 处 `except Exception:`，不少只记录类型名或静默忽略（例如模型加载、焦点驱动、UIA）；平台差异的现场日志往往不足以定位。建议保留兜底但统一记录裁剪后的根因，区分可重试与不可重试。
11. **`--diagnose` 不读取当前模型来源配置。** `diagnostics.collect()` 仍用默认 ASR / LLM 规格和本地文件大小判断；用户配置了自定义目录、服务地址或自定义 URL 后，诊断会报“未安装/缺失”而误导排错。建议让诊断汇总配置的 asr_source、llm_source、路径是否存在和服务 URL 可达性（不泄露 API key）。

### P3 — 结构与长期质量

12. **窗口重构后仍有较大的编排面：`main_window.py` 约 982 行，`app.py` 约 932 行，独立出来的 `model_windows.py` 约 495 行、`model_cards.py` 约 272 行。** 模型管理已拆成两个卡片窗口与纯数据模块，方向更清楚；但设置页、下载/模型任务、状态刷新仍在主窗口与 app 中集中。cleararch CMP-01 已按单用户桌面应用复核通过，建议下一步把下载任务与设置页也拆成独立 presenter/controller。
13. **UI 行为没有进入 pytest。** `tests/` 覆盖核心逻辑，CI 会在 Windows/macOS Python 3.12 上跑 pytest 与 CLI smoke；但快捷键捕获、模型表单、设置保存、悬浮窗等验证目前只在 .test-home 的离屏脚本。建议把关键离屏 smoke 收敛为可复现测试并加入 CI；本次由于不能抢占用户正在运行的实例和前台，只做离屏/回环验证，没有在真实全局键盘上按冲突快捷键。
14. **发布物未签名/公证，且没有安装器或卸载流程。** 这会让 Windows SmartScreen 与 macOS Gatekeeper 首次运行出现警告；便携 exe 移动位置后自启项也要等下次启动刷新。建议做代码签名/公证、版本化安装包与卸载说明。

## 三、做得好的部分（应保留）

- 默认本地路径不把音频或转写文本写入磁盘或日志；模型下载/服务地址是显式动作。日志只记录生成号、字符数、耗时等汇总。
- 流式 raw 更新与 AI 修正解耦，修正有差异预算/相似度守卫，失败保留原文；自身注入事件有抑制窗口（但需按第 3 条修复）。
- 模型默认下载使用固定 SHA-256，自定义模型明确不具固定哈希；压缩包路径穿越做了 resolve 校验；本地 llama-server 只绑定回环并带随机 Bearer key。
- 配置原子保存；测试使用本地回环 HTTP、离屏 Qt 与假输入，不需要真实前台窗口。
