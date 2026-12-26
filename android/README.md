# 语流听写 · Android 0.1.0（离线试用版）

面向 Android 10 及以上 ARM64 设备。安装包从本地签名构建，包名 io.yuliu.mobile，不与桌面应用共用设置或更新通道。尚未上传应用商店。

## 第一次听写

1. 在平板安装本地 APK。模型随包安装；请预留约 600 MB 空间，首次使用解包和校验模型需要几秒。应用无联网权限。
2. 打开「语流听写」，允许悬浮窗和麦克风，推荐允许通知，便于随时取消和关闭。首次使用只在应用前台点「开启悬浮听写」。
3. 悬浮按钮从准备切换为「听写」后即可退到其他应用。按下先显示开麦，变红后说话。左侧手柄可拖动或点开文字面板。
4. 短按一次开始，再按一次结束；按住超过 330 毫秒 时松手结束。点取消丢弃当前段，保留上一条。最长 2 分钟自动收尾。
5. 核对结果，点「复制文字」，在目标输入框粘贴。无需无障碍权限或更换输入法；目前不直接向其他应用注入文字。

## 待命、隐私和停止

- 使用麦克风类型前台服务预加载模型，只有触发听写才创建 AudioRecord。待命不是常开麦。长按开始不等待手势阈值；开始说话过早可能漏开头。
- 主页面或通知可关闭待命；熄屏会停止、取消未结束的一段。系统杀进程或撤权后需从可见页面重新开启。没有自启动、唤醒锁、保活绕过或常驻保证。部分安全页面会隐藏浮窗。
- 不联网，不向文件写入音频、听写历史或转写日志。最近结果留在进程内，点清空可移除。手动复制会写入系统剪贴板，清空页面不会清空系统剪贴板。
- 只包含桌面版的中英标点流式 ASR。没有桌面大模型纠错、焦点自动写回、跨设备同步或桌面更新器。

## 从源码构建

在仓库根目录执行。需 JDK 21、Python 3.11+、Android SDK Platform 35、Build Tools 35.0.0、NDK 27.2.12479018，已验证 macOS ARM64 主机。构建器直接调用 javac、d8、aapt2、NDK clang、zipalign、apksigner，无需下载 Gradle 依赖。

```sh
# 当前工程虚拟环境需有桌面模型清单的依赖和 sherpa-onnx==2.0.4
# 非默认路径：export YULIU_ASR_DIR=/path/to/model  # 直接含 4 个模型文件的目录
# 其他系统按需设置 JAVA_HOME、ANDROID_HOME、ANDROID_NDK_HOME。
.venv/bin/python android/build.py
```

输出 build/yuliu-android/Yuliu-Android-arm64.apk。首次构建从官方 release 获取 Android ARM64 库并核对摘要，可提前将同一归档放入 build/yuliu-android/deps/runtime.tar.bz2。APK 只使用本地已下载的原始模型，模型名、参数和哈希必须与桌面定义匹配。打包时和真机载入时均验证。

本地开发签名位于忽略目录下的 local-debug.jks，不提交或分发私钥。重建后覆盖安装需要原签名。用于正式发行时请使用专属私钥及环境变量 YULIU_KEYSTORE、YULIU_STOREPASS，不使用本地测试密钥。

## 验证（需独立设备同意）

`bash android/tests/check.sh` 在构建本地开发版后运行。脚本核验应用签名、对齐、无联网权限，按当前主线的模型清单逐项校验包内文件，再执行手势断言并生成同签名的独立测试包。脚本不会自动安装。默认依赖 macOS 中文合成语音 Tingting；其他平台可传入同段中文合成的 16 kHz、单声道 PCM16 WAV 路径。授权真机测试前确认平板已解锁、没有同名包；不要在已有个人数据的同名安装上运行或执行卸载。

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

仪器测试对真实悬浮按钮控件分发触摸事件，通过测试包将合成音频帧送入交付程序的队列，覆盖点按、长按、预览、取消、清空和停止。普通麦克风首批 320 帧样本只测读取时间并清零，未送入识别器。该测试不是人工口述的端到端准确率测试；未覆盖蓝牙、长待机、不同厂商省电策略和真实剪贴板跨应用粘贴。

## 依赖来源

- [离线流式模型](https://github.com/Gilgamesh-J/X-ASR)：x-asr-480ms-zh-en-punct，项目模型清单标为 Apache-2.0。
- [sherpa-onnx v2.0.4](https://github.com/k2-fsa/sherpa-onnx/releases/tag/v2.0.4)：Apache-2.0；[ONNX Runtime](https://github.com/microsoft/onnxruntime)：MIT。
- 本包用于本地侧载试用。公开再分发前应逐一核对模型与运行时的许可证、署名、NOTICE、第三方声明和应用商店的前台服务政策。
