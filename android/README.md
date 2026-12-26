# 语流听写 · Android 0.3.0（双模型开发版）

面向 Android 10 及以上 ARM64 设备。安装包从本地签名构建，包名 io.yuliu.mobile，不与桌面应用共用设置或更新通道。尚未上传应用商店。

## 第一次听写

1. 安装后打开「语流听写」，点「设置直接输入」。以下两种方式选一种即可：
   - **保留现有键盘（Android 13 及以上）**：点「打开无障碍设置」，由你在系统中开启「语流 · 直接输入」。使用系统无障碍输入法接口，未申请读取窗口、截图或模拟手势的能力。部分侧载安装的系统会限制此开关；此时可改用下一种方式。
   - **作为输入法使用（Android 10 及以上）**：在「管理输入法」中启用「语流 · 语音输入法」，再点「选择输入法」切到它。它只提供听写和切回其他键盘的入口，不提供拼音键盘。
2. 回到「实时听写」，按提示允许悬浮窗和麦克风，再点「开启悬浮听写」。建议允许通知，便于取消本段和关闭待命。首次加载会校验本机模型，等悬浮图标从半透明恢复正常再开始。
3. 在目标应用点输入框，让光标停在要写字的位置。点一下蓝紫色图标开始，再点一下结束；也可以按住说话、松开结束。拖动可移动图标。最长 2 分钟后自动结束。
4. 收尾后，识别文字通过当前编辑连接提交一次，替换已选文字或插入光标处。不需要预览、复制、粘贴，也不会自动发送。没有可用连接、系统标记的密码框、切换输入框、取消或锁屏时，不提交本段。个别自绘输入框不支持标准输入连接。

## 下载、导入和配置模型

打开「模型与修正」。如正在待命，先关闭待命。语音识别和智能修正可以分别配置，完成后再开启听写。

- **语音识别**：X-ASR 480 ms · 中英双语流式识别，安装包自带。首次使用时解包到应用私有目录，断网也能启动。需要重新拉取时点「重新下载」。
- **智能修正**：Qwen3.5 0.8B Instruct · 本地智能修正，默认关闭。点「下载并启用」安装约 580 MB 的 GGUF。听写结束后校对一次再写入。推理可能需要数秒，超时、未通过保护检查或不可用时沿用识别原文。点「关闭修正」可直接输入原文。
- **＋ 添加卡片**：两栏都可添加下载地址、本地模型或兼容服务，选用后独立生效。识别需要与内置流式 Zipformer Transducer 相同结构的 ZIP（含 `tokens.txt`、`decoder.onnx`、`joiner.int8.onnx`、`encoder.int8.onnx`），下载也支持以 `/` 结束的四文件目录。修正请选与 Qwen 聊天模板兼容的 GGUF 单文件。模型卡片不通用，任意 ONNX 或 GGUF 不保证兼容。只导入可信来源。
- **服务地址**：填写 HTTPS 根地址、模型 ID 和按需填写的密钥，路径自动补 `/v1`。本机开发可用 `http://127.0.0.1:端口`。识别走 `/audio/transcriptions`（16 kHz 单声道 WAV），修正走 `/chat/completions`。密钥以 Android Keystore 保护并绑定地址，服务请求不自动跨地址跳转。服务不可用时，远端识别失败不输入、远端修正失败保留原文。
- 下载请保持前台。官方文件使用和电脑相同的来源、大小和 SHA-256，写入临时目录并校验、试加载，成功才切换；自选文件记录导入摘要，不等于官方签名。删除前先切换至其他模型。识别约 170 MB，双模型安装和下载建议至少预留 1.5 GB，重下及导入另需临时空间。


## 待命、隐私和停止

- 使用麦克风类型前台服务预加载模型，只有触发听写才创建 AudioRecord。待命不是常开麦。长按开始不等待手势阈值；开始说话过早可能漏开头。
- 主页面或通知可关闭待命；熄屏会停止、取消未结束的一段。系统杀进程或撤权后需从可见页面重新开启。没有自启动、唤醒锁、保活绕过或常驻保证。部分安全页面会隐藏浮窗。
- 默认本机推理，不保存录音或识别历史。下载只向权重来源请求文件。仅启用识别服务才发送语音，启用修正服务才发送文字；可在首页查看当前发送范围。第三方服务和接收文字的目标应用各有自己的数据处理策略。
- 仅在主动听写时录音。系统禁用悬浮层的应用、密码框或不支持写入的编辑器不适合听写；收尾时保持当前输入框不变。

## 从源码构建

在仓库根目录执行。需 JDK 21、Python 3.11+、Android SDK Platform 35、Build Tools 35.0.0、NDK 27.2.12479018，已验证 macOS ARM64 主机。构建器直接调用 javac、d8、aapt2、NDK clang、zipalign、apksigner，无需下载 Gradle 依赖。 另需 CMake、Ninja 和可用的 C++17 工具链。

```sh
# 当前工程虚拟环境需有桌面模型清单的依赖和 sherpa-onnx==2.0.4
# 非默认路径：export YULIU_ASR_DIR=/path/to/model  # 直接含 4 个模型文件的目录
# 其他系统按需设置 JAVA_HOME、ANDROID_HOME、ANDROID_NDK_HOME。
.venv/bin/python android/build.py
```

输出 build/yuliu-android/Yuliu-Android-arm64.apk。首次构建从官方 release 获取 Android ARM64 库并核对摘要，可提前将同一归档放入 build/yuliu-android/deps/runtime.tar.bz2。APK 只内置本地已下载的原始识别权重，修正权重不打包，模型名、参数和哈希必须与桌面定义匹配。打包时和真机载入时均验证。

本地开发签名位于忽略目录下的 local-debug.jks，不提交或分发私钥。重建后覆盖安装需要原签名。用于正式发行时请使用专属私钥及环境变量 YULIU_KEYSTORE、YULIU_STOREPASS，不使用本地测试密钥。

Linux 构建时，若官方 Python 轮子不含 C 头文件，可用 `YULIU_SHERPA_INCLUDE` 指向包含 `sherpa-onnx/c-api/c-api.h` 的 include 根目录。工作流下载同版本官方头文件，构建器验证固定 SHA-256 后才交给 NDK 编译。

## GitHub 手动签名（不创建 Release）

只使用本项目的 GitHub 环境 `release`。ANDROID_KEYSTORE_BASE64 存放整个加密 PKCS12 密钥库的 Base64 编码，ANDROID_STORE_PASSWORD 存放库和私钥共用的高强度随机口令。Base64 不是加密，禁止放在普通 Variables、源码、日志、缓存或构建产物中。正式密钥别名为 android-release。

1. 在 GitHub Actions 选择 **Android signed APK → Run workflow**，由仓库所有者选 main 手动运行。推送、标签和 PR 不会触发正式签名。
2. 构建任务没有正式密钥，只上传开发签名的中间包。审核时核对提交、工作流差异、依赖和包摘要，确认无误后在待审批的 release 环境点 **Review deployments**。只有受信任的 main 代码才可批准。
3. 签名任务使用全新的 GitHub 托管机器，不检出项目，只在签名步骤获取两项 Secrets。签名后校验证书和对齐，正式成品为 **android-signed**，保留 3 天。不要分发中间包 android-candidate。此流程没有发布权限，不创建标签或 GitHub Release。

签名证书 SHA-256（公开，用于比对更新身份）：`121d3fc4309bd1e48a463af5aa7ca49ded530e0e2e797f2f3c18d2a8365b3385`。请用 apksigner verify --print-certs 核对。正式版和本地开发签名无法直接互相覆盖。以后更新请保持包名和签名不变并递增 versionCode。

**安全边界**：release 仅允许 main 分支，指定仓库所有者手动审批，禁用管理员绕过。单人维护允许本人审批自己发起的任务。环境内的 Secret 并非只绑定某一个流程，不要批准其他工作流、未知提交或未审查的重新运行。公开仓库的 Actions 产物可能被其他登录用户下载；正式签名任务只在已确认 APK 可以分发时运行。

GitHub 不支持导出已保存的 Secrets。首次配置和迁移时要另存一份加密密钥库，口令放独立密码管理器，验证恢复后再迁移设备。换电脑不能直接重新生成密钥替代原签名。

## 验证（需独立设备同意）

`bash android/tests/check.sh` 在构建本地开发版后运行。脚本核验应用签名、对齐、联网声明与默认禁止明文的网络策略，按当前主线的模型清单逐项校验包内文件，再执行手势、原图标、输入会话与密码类型断言并生成同签名的独立测试包。脚本不会自动安装。默认依赖 macOS 中文合成语音 Tingting；其他平台可传入同段中文合成的 16 kHz、单声道 PCM16 WAV 路径。授权真机测试前确认平板已解锁、没有同名包；不要在已有个人数据的同名安装上运行或执行卸载。

无需麦克风、悬浮窗或系统输入授权的独立验证：在专用测试安装中先选用两款默认模型，确认已安装修正权重，再执行下列命令。脚本会切换一次修正开关，完成后恢复默认两款。

```sh
adb shell am instrument -w -r -e models verify io.yuliu.mobile.test/io.yuliu.mobile.Smoke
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
adb uninstall io.yuliu.mobile
```

仪器测试向真实悬浮图标分发触摸事件，用合成音频喂给包内识别器，检查通过测试输入连接写入 EditText 指定光标一次、长按与点按输出、取消和停止。麦克风只测读取时序，不识别用户当天语音。该测试不代替用户自选第三方应用的授权真机验证。设备上还需检查失焦、密码框、锁屏、切回原键盘和悬浮窗拖动。

## 依赖来源

- [llama.cpp](https://github.com/ggml-org/llama.cpp)：按 `llama-cpp-python==0.3.38` 源包和固定摘要取源码，经 NDK 编译 ARM64 CPU 运行时，包内附许可证。修正权重 [Qwen](https://huggingface.co/Qwen) 单独下载。

- [离线流式模型](https://github.com/Gilgamesh-J/X-ASR)：x-asr-480ms-zh-en-punct，项目模型清单标为 Apache-2.0。
- [sherpa-onnx v2.0.4](https://github.com/k2-fsa/sherpa-onnx/releases/tag/v2.0.4)：Apache-2.0；[ONNX Runtime](https://github.com/microsoft/onnxruntime)：MIT。
- 本包用于本地侧载试用。公开再分发前应逐一核对模型与运行时的许可证、署名、NOTICE、第三方声明和应用商店的前台服务政策。
