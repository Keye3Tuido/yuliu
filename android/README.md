# 语流听写 · Android

支持 Android 10 及以上 ARM64 设备，包名 `io.yuliu.mobile`。从 [GitHub Releases](https://github.com/Keye3Tuido/yuliu/releases) 下载 `Yuliu-Android-v<版本>-arm64.apk`，点开即可安装，不需要解压文件。请用相同正式签名的 APK 覆盖升级，不要用开发版覆盖正式版。

**从旧版升级**：0.4.0 和 0.4.1 的更新检查只识别 ZIP。切换到 APK 分发时，旧用户需通过上面的发布页手动下载安装一次。历史版本仍保留原 ZIP。新版「检查 Android 更新」只核对本平台版本，由用户点按钮下载，不自动安装。

## 第一次听写

1. 首次打开「语流听写」，按手机版本设置直接输入：
   - **Android 13 及以上**：点「打开无障碍设置」，优先进入「语流 · 直接输入」详情，不支持时进入无障碍列表，找到该服务并开启。无需更换键盘。
   - **Android 10–12**：系统没有上述直接输入接口，需在「管理输入法」启用「语流 · 语音输入法」，再点「选择输入法」切换。
2. 首次打开应用后，语流在后台从 APK 解压并校验内置模型，无需联网。回到「实时听写」，按提示允许悬浮窗和麦克风后，再点「开启悬浮听写」。等到显示「已就绪，可以听写」后再点悬浮图标。
3. 点选输入框，轻点悬浮图标开始，再点一次结束；或按住约 330 毫秒，等波形亮起后说话，松开结束。长按开始前拖动只移动图标，开始后滑动不会中断。图标会根据键盘位置上移；取不到高度时，在编辑期间尽量留在屏幕上部。
   没有可用输入框时，图标呈半透明灰色。麦克风就绪后，按钮变绿并显示跳动的波纹；收尾时显示旋转进度环，处理完成后恢复待命。
4. 使用 X-ASR 时，首次点进普通输入框，系统提供光标位置后就能边说边出字，无需先输入一段。保留原键盘时，初始光标迟到时只暂存最新文本，收到定位后补写；此后只选中有变化的后缀，确认选区再替换；语流输入法使用临时组合文字。已选中文字时仍向焦点输入，由目标应用按普通打字替换选区（语流不专门跟踪或回删选区内容）；处于其他输入法组词中或光标位置未知时，仅预览，不覆盖。最长听写 2 分钟。
5. 移动光标或切换到另一个可写输入框时继续听写，不再回改前一位置的文字。锁屏、密码框或取消会停止听写。

## 识别模型和本机修正

在「模型与修正」中选择识别模式。修改前请先关闭待命。

- **X-ASR（默认）**：实时输出普通话和英语。升级后保留手动选择的模式；未指定模式时仅启用 X-ASR。
- **SenseVoiceSmall**：支持普通话、英语、粤语、日语和韩语。不支持流式输出，单独启用时按段显示，结束后补齐尾句。
- **双开（可选）**：X-ASR 实时输出，SenseVoiceSmall 在结束时复核。双开会占用更多内存，收尾可能更慢。
- **Qwen 本机修正常开**：旧版关闭或删除过的模型从安装包离线恢复。模型不可用、超时或结果未通过校验时保留原文。
- **Qwen 整理模板**：点「选择整理模板或自定义提示词」，选「原样输出」（基础纠错）、「精简口语」、「翻译」或「自定义」。翻译支持选择或手填目标语言，自定义支持最多 1000 字。切换模板会保留已保存的语言和提示词；「恢复默认提示词」切回精简口语。
- 仅提供内置模型，模型来源和描述只读，不提供重新下载。首次离线准备会显示进度。

- 三模型 APK 约 887 MB。X-ASR 解压约 169 MB，SenseVoiceSmall 约 240 MB，Qwen 约 580 MB。考虑安装和更新临时空间，建议至少预留 3 GB。


## 待命、隐私和停止

- 使用麦克风类型前台服务预加载模型，只有触发听写才创建 AudioRecord。待命不是常开麦。按住时请等波形亮起再开口。
- 主页面或通知可关闭待命。熄屏会取消当前听写，隐藏悬浮窗；服务仍在时，解锁只恢复待命，不自动开麦。系统结束进程或手机重启后，请打开语流重新开启悬浮听写。
- **重新打开或重启手机后**：显示「已开启，等待连接」表示系统仍保留开关，先解锁手机并等系统连接，不要反复关开。连接恢复后界面自动刷新。显示尚未授权时，在系统辅助功能查看「语流 · 直接输入」是否已关闭；若确实关闭，只能由用户重新开启。
- **后台运行建议**：应用被系统关闭后，无障碍权限需要重新开启。建议允许语流后台运行，这样只需在手机重启后重新开启一次。以荣耀手机为例：在「应用 → 应用管理 → 语流听写 → 耗电详情 → 启动管理」中启用「手动管理 → 允许后台运行」。
- **vivo / iQOO（OriginOS）**：开启无障碍后直接按 Home 键回到桌面，再从桌面打开语流；不要按返回键退回无障碍列表。权限管理：设置 → 应用 → 权限管理 → 语流听写，允许「关联启动」「悬浮窗」「后台弹出界面」。后台耗电：设置 → 应用 → 应用管理 → 语流听写 → 电量 → 后台耗电管理，选择「允许后台耗电」。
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

无需麦克风、悬浮窗或系统输入授权的验证：专用测试安装中先选 X-ASR 单卡及 Qwen「原样输出」。`verify` 检查修正常开，`dual` 验证默认单开和手动双开，`prepare` 验证首次解压、重复启动和旧版关闭后的恢复。需额外预留约 1 GB。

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

在真实编辑框里按系统版本试用对应的输入方式。换到新输入框后不挪动光标、不预先打字，直接开始听写。检查轻点和长按均能输入；松手前能看到实时文字，收尾不重复；拖动不开麦，按住录音后移动不中断；输入法弹出、旋转、收起时图标留在可用区域。移动光标或切换可写输入框后确认继续听写、不覆盖旧内容。不要在这项测试中运行 `adb shell uiautomator dump`：它会临时抑制无障碍服务，使语流误显示「设置直接输入」。正常使用不需要这条命令。

分别测试重开应用和重启手机：核对系统开关是否保留，等待连接后不再提示授权。测试听写期间锁屏、解锁后只恢复待命，之前的结果不能继续写入。

## 依赖来源

- [llama.cpp](https://github.com/ggml-org/llama.cpp)：按 `llama-cpp-python==0.3.38` 源包和固定摘要取源码，经 NDK 编译 ARM64 CPU 运行时，包内附许可证。随包附 [Qwen 量化版](https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF)、[模型许可](licenses/models-Apache-2.0.txt)和[来源](licenses/models-NOTICE.txt)。

- [离线流式模型](https://github.com/Gilgamesh-J/X-ASR)：x-asr-480ms-zh-en-punct，项目模型清单标为 Apache-2.0。
- [SenseVoiceSmall](https://huggingface.co/FunAudioLLM/SenseVoiceSmall)：FunAudioLLM / FunASR，Alibaba Group。[sherpa-onnx 转换版](https://k2-fsa.github.io/sherpa/onnx/sense-voice/pretrained.html)，[模型许可](licenses/SenseVoice-MODEL_LICENSE.md)。
- [sherpa-onnx v2.0.4](https://github.com/k2-fsa/sherpa-onnx/releases/tag/v2.0.4)：Apache-2.0；[ONNX Runtime](https://github.com/microsoft/onnxruntime)：MIT。
- 本包用于本地侧载试用。公开再分发前应逐一核对模型与运行时的许可证、署名、NOTICE、第三方声明和应用商店的前台服务政策。
