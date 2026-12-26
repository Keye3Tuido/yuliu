# 语流听写 · Android

支持 Android 10 及以上 ARM64 设备，包名 `io.yuliu.mobile`。从 [GitHub Releases](https://github.com/Keye3Tuido/yuliu/releases) 下载 `Yuliu-Android-v<版本>-arm64.apk`，点开即可安装，不需要解压文件。请用相同正式签名的 APK 覆盖升级，不要用开发版覆盖正式版。

**从旧版升级**：0.4.0 和 0.4.1 的更新检查只识别 ZIP。切换到 APK 分发时，旧用户需通过上面的发布页手动下载安装一次。历史版本仍保留原 ZIP。新版「检查 Android 更新」只核对本平台版本，由用户点按钮下载，不自动安装。

## 第一次听写

1. 首次打开「语流听写」，按手机版本设置直接输入：
   - **Android 13 及以上**：点「打开无障碍设置」，优先进入「语流 · 直接输入」详情，不支持时进入无障碍列表，找到该服务并开启。无需更换键盘。
   - **Android 10–12**：系统没有上述直接输入接口，需在「管理输入法」启用「语流 · 语音输入法」，再点「选择输入法」切换。
2. 首次打开应用后，语流在后台从 APK 解压并校验内置模型，无需联网。回到「实时听写」，按提示允许悬浮窗和麦克风，检查并确认后台启动设置后，再点「开启悬浮听写」。等到显示「已就绪，可以听写」后再点悬浮图标。
3. 点选输入框，轻点悬浮图标开始，再点一次结束；或按住约 330 毫秒，等波形亮起后说话，松开结束。长按开始前拖动只移动图标，开始后滑动不会中断。图标会根据键盘位置上移；取不到高度时，在编辑期间尽量留在屏幕上部。
4. 使用 X-ASR 时，首次点进普通输入框，系统提供光标位置后就能边说边出字，无需先输入一段。保留原键盘时，初始光标迟到时只暂存最新文本，收到定位后补写；此后只选中有变化的后缀，确认选区再替换；语流输入法使用临时组合文字。已选中文字、处于其他输入法组词中或光标位置未知时，仅预览，不覆盖选区。普通文本框仍保持同一连接时，异常中止可短暂显示「点按复制本段」，15 秒后隐藏，仅点击后才写入剪贴板。最长听写 2 分钟。
5. 改变输入焦点、手动移动光标、锁屏或取消后，不再追写。只有还能确认本段范围时才能撤回临时文字；部分应用可能保留预览。密码框不支持听写。

## 选择识别模型和整理模板

打开「模型与修正」。如正在待命，先关闭待命。语音识别和智能修正可以分别配置，完成后再开启听写。

- **X-ASR**：普通话、英语，中英实时听写，断网可用。
- **SenseVoiceSmall**：普通话、英语，额外支持粤语、日语、韩语。使用五语原版的 INT8 转换，单独启用时长语音按段显示，结束后补齐尾句。
- **同时启用两张内置卡（默认）**：X-ASR 先实时出字，SenseVoiceSmall 在独立线程分段处理，结束时核对。遇到明确的日语假名、韩文或粤语特征会考虑五语结果；普通文字冲突倾向保留 X-ASR。启用本机修正时，Qwen 仅在文字一致、断句不同等低风险情况下辅助选择。双开占用更多内存，耗时和准确度视设备与语言而异。 新安装和未记录双开偏好的旧配置使用双开。点「仅用此模型」后记住选择，重下 X-ASR 不会切换模式。
- **智能修正**：内置 Qwen3.5-0.8B Q4_K_M，首次打开自动准备模型，但不会自动开启修正。需要时在模型卡启用。修正超时、不可用或未通过保护时保留原文。关闭修正不影响基本听写。
- **卡片描述**：每张卡都有独立的模型来源和可编辑说明（最多 500 字）。修正卡点「编辑描述与整理模板」。描述仅供自己查看。已隐藏自选模型和第三方服务，不再用原服务听写。
- **整理模板**：每张修正卡单独保存。「原样输出」不加额外提示词，仍做基础纠错；「精简口语」删除无意义的口头词，保留有实际含义的连接词；「翻译」选择或手填目标语言，默认中文；「自定义」支持 1000 字多行要求，点「恢复默认提示词」切回「精简口语」。自定义整理保留原文语言，翻译请使用专用模板。
- **长文翻译**：本地模型按稳定短句处理，每段最多 64 个 UTF-16 单元；翻译完成一段就显示一段。结束后会继续处理积压片段，速度取决于设备。模型失败或校验不通过的片段保留原文，请核对时间、数字和否定含义。
- 重新下载或解压修正模型时，底部固定显示进度和取消按钮。到 100% 后仍需校验、试运行。大文件重新下载时尝试三路并行，不支持分段则退回单路。
- 三模型 APK 约 887 MB。X-ASR 解压约 169 MB，SenseVoiceSmall 约 240 MB，Qwen 约 580 MB。考虑安装和更新临时空间，建议至少预留 3 GB。


## 待命、隐私和停止

- 使用麦克风类型前台服务预加载模型，只有触发听写才创建 AudioRecord。待命不是常开麦。按住时请等波形亮起再开口。
- 主页面或通知可关闭待命。熄屏会取消当前听写，隐藏悬浮窗和复制入口；服务仍在时，解锁只恢复待命，不自动开麦。系统结束进程或手机重启后，请打开语流重新开启悬浮听写。
- **重新打开或重启手机后**：显示「已开启，等待连接」表示系统仍保留开关，先解锁手机并等系统连接，不要反复关开。连接恢复后界面自动刷新。显示尚未授权时，在系统辅助功能查看「语流 · 直接输入」是否已关闭；若确实关闭，只能由用户重新开启。
- **后台启动（必需）**：在语流设置中打开应用详情或电池设置。如有「应用启动管理」，找到语流，关闭自动管理，改为手动管理，允许后台启动或后台活动。没有该选项时，检查应用电池设置，允许后台运行。返回语流点「我已检查并允许后台运行」。系统明确限制后台运行时无法确认。用户确认不等于系统授权；放宽限制可能增加耗电，不能保证进程常驻。
- 本机推理，不保存录音和听写历史。语流不读取输入框正文或剪贴板；识别预览只在当前听写期间显示，不写入系统通知。目标应用和当前使用的键盘各有自己的数据处理规则。
- 仅在主动听写时录音。系统禁用悬浮层的应用、密码框或不支持写入的编辑器不适合听写；收尾时保持当前输入框不变。

## 从源码构建

在仓库根目录执行。需 JDK 21、Python 3.11+、Android SDK Platform 35、Build Tools 35.0.0、NDK 27.2.12479018，已验证 macOS ARM64 主机。构建器直接调用 javac、d8、aapt2、NDK clang、zipalign、apksigner，无需下载 Gradle 依赖。 另需 CMake、Ninja 和可用的 C++17 工具链。

```sh
# 当前工程虚拟环境需有桌面模型清单的依赖和 sherpa-onnx==2.0.4
# 非默认路径：export YULIU_ASR_DIR=/path/to/model  # 直接含 4 个模型文件的目录
#             export YULIU_LLM_DIR=/path/to/llm  # 修正 GGUF 所在目录
#             export YULIU_SENSEVOICE_DIR=/path/to/sensevoice  # model.int8.onnx 和 tokens.txt
# 其他系统按需设置 JAVA_HOME、ANDROID_HOME、ANDROID_NDK_HOME。
.venv/bin/python android/build.py
```

输出 build/yuliu-android/Yuliu-Android-arm64.apk。首次构建从官方 release 获取 Android ARM64 库并核对摘要，可提前将同一归档放入 build/yuliu-android/deps/runtime.tar.bz2。APK 压缩内置三套模型。提前准备 X-ASR 四个文件及 Qwen GGUF；若未设置五语目录，脚本会下载并校验固定的 2024-07-17 归档。所有权重打包前均检查大小与摘要。

本地开发签名位于忽略目录下的 local-debug.jks，不提交或分发私钥。重建后覆盖安装需要原签名。用于正式发行时请使用专属私钥及环境变量 YULIU_KEYSTORE、YULIU_STOREPASS，不使用本地测试密钥。

Linux 构建时，若官方 Python 轮子不含 C 头文件，可用 `YULIU_SHERPA_INCLUDE` 指向包含 `sherpa-onnx/c-api/c-api.h` 的 include 根目录。工作流下载同版本官方头文件，构建器验证固定 SHA-256 后才交给 NDK 编译。

## GitHub 手动签名（不创建 Release）

后续正式版本随 macOS、Windows 一起发布，Android 版本独立维护。先阅读[三平台联合发布手册](../docs/07-release.md)，再按 [Android 签名与验收手册](RELEASE.md)构建、审核和交付 Android 包。

只使用本项目的 GitHub 环境 `release`。ANDROID_KEYSTORE_BASE64 存放整个加密 PKCS12 密钥库的 Base64 编码，ANDROID_STORE_PASSWORD 存放库和私钥共用的高强度随机口令。Base64 不是加密，禁止放在普通 Variables、源码、日志、缓存或构建产物中。正式密钥别名为 android-release。

1. 在 GitHub Actions 选择 **Android signed APK → Run workflow**，由仓库所有者选 main 手动运行。推送、标签和 PR 不会触发正式签名。
2. 构建任务没有正式密钥，只上传开发签名的中间包。审核时核对提交、工作流差异、依赖和包摘要，确认无误后在待审批的 release 环境点 **Review deployments**。只有受信任的 main 代码才可批准。
3. 签名任务使用全新的 GitHub 托管机器，不检出项目，只在签名步骤获取两项 Secrets。签名后校验证书和对齐，正式成品为 **android-signed**，保留 3 天。不要分发中间包 android-candidate。此流程没有发布权限，不创建标签或 GitHub Release。

签名证书 SHA-256（公开，用于比对更新身份）：`121d3fc4309bd1e48a463af5aa7ca49ded530e0e2e797f2f3c18d2a8365b3385`。请用 apksigner verify --print-certs 核对。正式版和本地开发签名无法直接互相覆盖。以后更新请保持包名和签名不变并递增 versionCode。

**安全边界**：release 仅允许 main 分支，指定仓库所有者手动审批，禁用管理员绕过。单人维护允许本人审批自己发起的任务。环境内的 Secret 并非只绑定某一个流程，不要批准其他工作流、未知提交或未审查的重新运行。公开仓库的 Actions 产物可能被其他登录用户下载；正式签名任务只在已确认 APK 可以分发时运行。

GitHub 不支持导出已保存的 Secrets。首次配置和迁移时要另存一份加密密钥库，口令放独立密码管理器，验证恢复后再迁移设备。换电脑不能直接重新生成密钥替代原签名。

## 验证（需独立设备同意）

`bash android/tests/check.sh` 在构建本地开发版后运行。脚本核验应用签名、对齐、联网声明与默认禁止明文的网络策略，按当前主线的模型清单逐项校验包内文件，再执行手势、原图标、输入会话与密码类型断言并生成同签名的独立测试包。脚本不会自动安装。默认依赖 macOS 中文合成语音 Tingting；其他平台可传入同段中文合成的 16 kHz、单声道 PCM16 WAV 路径。授权真机测试前确认平板已解锁、没有同名包；不要在已有个人数据的同名安装上运行或执行卸载。

无需麦克风、悬浮窗或系统输入授权的验证：专用测试安装中先选 X-ASR 单卡及 Qwen「原样输出」。`verify` 会短暂切换修正开关。`dual` 在隔离目录内分别验证五语单选和双开。 `prepare` 使用独立目录检查首次自动解压、重复启动和修正开关，需额外预留约 1 GB。

```sh
adb shell am instrument -w -r -e models verify io.yuliu.mobile.test/io.yuliu.mobile.Smoke
adb shell am instrument -w -r -e models dual io.yuliu.mobile.test/io.yuliu.mobile.Smoke
adb shell am instrument -w -r -e models prepare io.yuliu.mobile.test/io.yuliu.mobile.Smoke
# 确认包含 INPUT_ONCE、PASS 和 INSTRUMENTATION_CODE: -1；断言失败时即使 adb 退出 0 也不算通过。
```

下方为另需明确授权的悬浮和录音测试，仅使用专用测试机。
```sh
adb install build/yuliu-android/Yuliu-Android-arm64.apk
adb install -t build/yuliu-android/check/test.apk
adb shell pm grant io.yuliu.mobile android.permission.RECORD_AUDIO
adb shell pm grant io.yuliu.mobile android.permission.POST_NOTIFICATIONS  # 仅 Android 13+
adb shell cmd appops set io.yuliu.mobile SYSTEM_ALERT_WINDOW allow
adb shell am instrument -w -r io.yuliu.mobile.test/io.yuliu.mobile.Smoke
# 确认输出含 CANCEL_OK STOPPED PASS 且 INSTRUMENTATION_CODE: -1
adb uninstall io.yuliu.mobile.test
```

仪器测试向真实悬浮图标分发触摸事件，用合成音频喂给包内识别器，检查松手前的实时写入、最终替换不重复、长按与点按输出、取消和停止。默认只测麦克风读取时序，不识别用户当天语音。该测试不代替用户自选第三方应用的授权真机验证。设备上还需检查失焦、密码框、锁屏、切回原键盘和悬浮窗拖动。

模型卡测试（`cards` 加回环端口）使用独立的偏好设置和缓存目录，结束时清理临时数据，并核对应用原来的卡片与选择未变。测试音频只打进测试 APK。

真麦克风回放测试需要用户在安静环境中明确同意录音、解锁平板，在应用中开启麦克风和悬浮窗权限，并选用两套本地默认模型。断开耳机，用适中的媒体音量。在卸载测试包前运行以下命令：

```sh
adb shell am instrument -w -r -e models soundbox io.yuliu.mobile.test/io.yuliu.mobile.Smoke  # 使用独立的测试框连接
adb shell am instrument -w -r -e models acoustic io.yuliu.mobile.test/io.yuliu.mobile.Smoke  # 依赖系统输入服务已连接
```

这两项都通过扬声器播放合成中文，实际收音、识别和修正，只核验专用输入框内的关键词、光标和提交次数，不把录音写到文件。`soundbox` 不证明跨应用直写可用。仪器进程重启会打断系统服务；如果系统仍显示已启用但应用未连接，请由用户自行重新连接直接输入。

### 跨应用直写验收

在真实编辑框里按系统版本试用对应的输入方式。换到新输入框后不挪动光标、不预先打字，直接开始听写。检查轻点和长按均能输入；松手前能看到实时文字，收尾不重复；拖动不开麦，按住录音后移动不中断；输入法弹出、旋转、收起时图标留在可用区域。移动光标或切换输入框后确认没有追写。不要在这项测试中运行 `adb shell uiautomator dump`：它会临时抑制无障碍服务，使语流误显示「设置直接输入」。正常使用不需要这条命令。

分别测试重开应用和重启手机：核对系统开关是否保留，等待连接后不再提示授权。测试听写期间锁屏、解锁后只恢复待命，之前的结果不能继续写入。

## 依赖来源

- [llama.cpp](https://github.com/ggml-org/llama.cpp)：按 `llama-cpp-python==0.3.38` 源包和固定摘要取源码，经 NDK 编译 ARM64 CPU 运行时，包内附许可证。随包附 [Qwen 量化版](https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF)、[模型许可](licenses/models-Apache-2.0.txt)和[来源](licenses/models-NOTICE.txt)。

- [离线流式模型](https://github.com/Gilgamesh-J/X-ASR)：x-asr-480ms-zh-en-punct，项目模型清单标为 Apache-2.0。
- [SenseVoiceSmall](https://huggingface.co/FunAudioLLM/SenseVoiceSmall)：FunAudioLLM / FunASR，Alibaba Group。[sherpa-onnx 转换版](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html)，[模型许可](licenses/SenseVoice-MODEL_LICENSE.md)。
- [sherpa-onnx v2.0.4](https://github.com/k2-fsa/sherpa-onnx/releases/tag/v2.0.4)：Apache-2.0；[ONNX Runtime](https://github.com/microsoft/onnxruntime)：MIT。
- 本包用于本地侧载试用。公开再分发前应逐一核对模型与运行时的许可证、署名、NOTICE、第三方声明和应用商店的前台服务政策。
