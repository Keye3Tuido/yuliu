# 语流听写 · Android

支持 Android 10 及以上 ARM64 设备，包名 `io.yuliu.mobile`。从 [GitHub Releases](https://github.com/Keye3Tuido/yuliu/releases) 下载 `Yuliu-Android-v<版本>-arm64.apk`，点开即可安装，不需要解压文件。请用相同正式签名的 APK 覆盖升级，不要用开发版覆盖正式版。

**从旧版升级**：0.4.0 和 0.4.1 的更新检查只识别 ZIP。切换到 APK 分发时，旧用户需通过上面的发布页手动下载安装一次。历史版本仍保留原 ZIP。新版「检查 Android 更新」只核对本平台版本，由用户点按钮下载，不自动安装。

## 第一次听写

1. 首次打开「语流听写」，按手机版本选择输入方式：
   - **Android 13 及以上**：可以直接使用，无需先开启无障碍。无障碍未开启或未连接时，语流自动使用**剪贴板模式**：听写结束后把最终文字复制到剪贴板，再长按输入框选择「粘贴」。若希望自动写入当前输入框并保留现用键盘，可点「打开无障碍设置」开启「语流 · 直接输入」，按系统页面允许后返回语流即可；若系统只打开无障碍列表，请在列表中找到并开启该服务（部分手机在「已下载的应用」中）。
   - **Android 10–12**：系统没有上述直接输入接口，需在「管理输入法」启用「语流 · 语音输入法」，再点「选择输入法」切换。
2. 首次打开应用后，语流在后台从 APK 解压并校验内置模型，无需联网。回到「实时听写」，按提示允许悬浮窗和麦克风后，再点「开启悬浮听写」。等到显示「已就绪，可以听写」后再点悬浮图标。
3. 点选输入框，轻点悬浮图标开始，再点一次结束；或按住约 330 毫秒，等波形亮起后说话，松开结束。长按开始前拖动只移动图标，开始后滑动不会中断。图标会根据键盘位置上移；取不到高度时，在编辑期间尽量留在屏幕上部。
   没有可用输入框时，图标呈半透明灰色。麦克风就绪后，按钮变绿并显示跳动的波纹；收尾时显示旋转进度环，处理完成后恢复待命。
   剪贴板模式下不需要先点选输入框；识别结束后悬浮窗提示「内容已录入剪贴板」，约 1 秒后渐隐，随后长按输入框选择「粘贴」即可。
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
- **重新打开或重启手机后**：显示「已开启，等待连接」表示系统仍保留开关，先解锁手机并等系统连接，不要反复关开。连接恢复后界面自动刷新。显示尚未授权时，点「打开无障碍设置」进入「语流 · 直接输入」详情页确认开关；若确实关闭，由用户重新开启。
- **后台运行建议**：应用被系统关闭后，无障碍权限需要重新开启。请在「设置 → 后台运行权限」中按页面提示完成系统设置；不同系统显示的名称可能是「自启动」「关联启动」「后台弹出界面」或「电池优化」。完成配置后，切到后台或清理最近任务不会结束听写。
- **最近任务**：听写运行期间，语流会从最近任务隐藏自身；清理最近任务不会停止听写，停止待命后卡片恢复。首次授权时仍会正常打开对应系统页面。
- **若开启无障碍后仍显示未开启**：点「打开无障碍设置」进入「语流 · 直接输入」详情页确认开关已开启并在系统弹窗中允许，然后返回语流。OriginOS 16 实测：从系统设置进入无障碍列表会清空第三方无障碍服务；语流的按钮会直接打开服务详情页，开启后不要再去该列表。若系统清理后台后无障碍再次失效，重新完成「后台运行权限」中的设置。
- 本机推理，不保存录音和听写历史。语流不读取输入框正文或剪贴板；剪贴板模式会把最终文字写入系统剪贴板（标记为敏感内容），由系统按规则自动清理，其他获得焦点的应用仍可能读取。识别预览只在当前听写期间显示，不写入系统通知。目标应用和当前使用的键盘各有自己的数据处理规则。
- 仅在主动听写时录音。系统禁用悬浮层的应用、密码框或不支持写入的编辑器不适合听写；收尾时保持当前输入框不变。

## 权限页适配说明（维护者）

应用界面不展示品牌，也不需要用户选择路径。悬浮窗和无障碍按钮在打开前都会确认系统确有对应页面，再按「厂商专用页 → Android 标准页 → 应用信息 → 应用列表 → 系统设置」依次尝试，打开第一个可用的页面；Android 11+ 需要的厂商包已声明在 `AndroidManifest.xml` 的 `<queries>` 中。

| 系统 / 品牌 | 悬浮窗页的尝试顺序 |
| --- | --- |
| vivo / iQOO（OriginOS） | vivo「悬浮窗」管理列表（`com.iqoo.secure.FLOATWINDOWMANAGER`，可搜索），其次权限管理页，再次 Android 标准页 |
| 小米 / 红米 / POCO（MIUI，未关闭系统优化） | 应用权限编辑页（`miui.intent.action.APP_PERM_EDITOR`），其次 Android 标准页 |
| 小米 / 红米 / POCO（HyperOS） | Android 标准悬浮窗列表；旧权限编辑页把悬浮窗藏在「其他权限」里，故不使用 |
| 华为（EMUI / HarmonyOS） | 手机管家悬浮窗管理（`AddViewMonitorActivity`），其次 Android 标准页、手机管家 |
| 荣耀（MagicOS） | Android 标准悬浮窗页 |
| OPPO / 一加 / realme（ColorOS） | Android 标准悬浮窗页；旧版安全中心页面仅在标准入口失败后探测；应用详情附带 OPPO 的权限页参数 |
| 魅族（Flyme） | 应用权限设置页（`com.meizu.safe.security.SHOW_APPSEC`），其次 Android 标准页 |
| 三星（One UI） | Android 标准悬浮窗页，其次 AppOps 详情页 |
| 其他 Android 设备 | Android 标准「显示在其他应用上层」权限页 |

进入的是应用列表时，界面会提示先找到「语流听写」。无障碍入口在 vivo / iQOO 上直接打开系统设置导出的「语流 · 直接输入」详情页（`com.vivo.settings.VivoSubSettings` 承载 `ToggleAccessibilityServicePreferenceFragment`），不经过 vivo 的无障碍列表：OriginOS 16.0 真机实测，进入该列表会立即清空第三方无障碍服务（`enabled_accessibility_services` 变空、服务解绑），按返回键从详情页回到列表也会触发；把 `canRetrieveWindowContent` 改为 `true` 不能阻止清空，因此保持 `false`。详情页以 `NEW_TASK | MULTIPLE_TASK | EXCLUDE_FROM_RECENTS` 在独立任务中打开：如果留在语流任务栈顶，按 Home 后点桌面图标会恢复详情页并再次清空服务；独立任务让桌面图标直接回到语流主界面，详情页也不出现在最近任务中。其他设备先尝试标准服务详情页（AOSP 以签名权限保护，普通应用通常无法直达），再进入无障碍列表，再回退应用信息和设置。vivo 的悬浮窗专用页、后台权限页和无障碍详情页已在 OriginOS 16.0 真机验证；华为、荣耀、OPPO、三星和魅族的厂商入口依据 XXPermissions 2025 年的实现与公开组件名编写，未逐一真机验证，标准入口均已保留。

### 后台权限与最近任务

「后台运行权限」中的按钮由 `SystemPages` 按目标包是否安装、页面是否存在逐项探测后打开：

| 系统 / 品牌 | 后台权限入口 |
| --- | --- |
| vivo / iQOO（OriginOS） | `permission.intent.action.softPermissionDetail`（`packagename`、`uid`、`exp_from`）直达该应用的「所有权限」页，分别对应「关联启动」「后台弹出界面」；「后台耗电」先打开 `com.iqoo.powersaving` 的应用耗电详情（`PowerUsageSummaryActivity.search` + `package_name`），再点「后台耗电管理」选择「允许后台耗电」。该页受系统签名权限保护，第三方无法直达 |
| 小米 / 红米 / POCO | 自启动管理（`AutoStartManagementActivity`）；后台耗电入口为 `HiddenAppsConfigActivity`（`package_name` + `package_label`） |
| 华为 / 荣耀 | 系统管家的应用启动管理（`StartupNormalAppListActivity`、`StartupAppControlActivity`、`ProtectActivity`）；电池优化走标准入口 |
| OPPO / 一加 / realme | 安全中心/电池管理的多代自启动页（`StartupAppListActivity` 等，含 `com.oplus.safecenter`、`com.oplus.battery`、`com.coloros.safe` 等包）；ColorOS 还会扫描这些厂商包中类名包含 `startupapplist` / `autostart` 的 Activity；电池页 `PowerControlActivity` / `PowerUsageModelActivity` |
| 三星（One UI） | 电池页 `CheckableAppListActivity`、`com.samsung.android.sm.battery.ui.BatteryActivity`、`com.samsung.android.sm.ui.battery.BatteryActivity` |
| 魅族（Flyme） | 后台管理（`com.meizu.safe.security.background_manager_settings`，目标包 `com.meizu.safe`）；备选组件 `com.meizu.safe/com.meizu.safe.permission.SmartBGActivity` |
| 其他 Android 设备 | `Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`（已声明 `REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`），失败后回退电池优化列表、应用信息和系统设置 |

显式组件用 `PackageManager.getActivityInfo(ComponentName, 0)` 判断是否存在，隐式 action 才使用 `resolveActivity`；`<queries>` 已覆盖上述厂商包（包括 `com.coloros.safe`、`com.coloros.phonemanager`、`com.oplus.phonemanager`）。小米、华为、荣耀、OPPO / 一加 / realme、魅族等已知会提供自启动或后台管理页的系统，即使新版本改了类名、没有命中固定组件，界面仍保留「自启动」行；点击后依次尝试已探测到的页面、应用信息和系统设置，不会再因为探测不到组件而整行消失。

听写服务运行或正在启动时，`MainActivity.syncRecents()` 对自身任务调用 `AppTask.setExcludeFromRecents(true)`，停止待命后恢复为 `false`。OriginOS 16.0 真机验证：按 Home 后最近任务不显示语流，点击「一键清理」后进程、前台服务、无障碍和悬浮窗仍存活；即使从语流前台直接打开最近任务并上滑移除可见卡片，进程仍存活；停止听写后卡片恢复。首次授权（无障碍、悬浮窗、麦克风、通知及各项后台权限）仍由原按钮打开对应系统页面。vivo 的后台权限按钮和最近任务保护已在真机验证；其他品牌的厂商后台入口未逐一真机验证。

OriginOS 16.0 真机验证了无障碍直达流程：应用内按钮打开「语流 · 直接输入」详情页，开启并在系统弹窗中允许后，按返回键或按 Home 后从桌面图标打开语流，权限都保留、服务已绑定，界面直接显示「已连接」，无需回到桌面重新打开授权页。对照实验确认：进入系统无障碍列表会清空已开启的语流无障碍；修改 `canRetrieveWindowContent` 为 `true` 仍会在返回列表时被清空（已保持 `false`）；详情页留在语流任务栈顶时，按 Home 后点桌面图标恢复详情页也会清空，独立任务消除了这条路径。按 Home 后无前台服务、息屏并等待 6 分钟，无障碍仍启用并绑定；进程被 vivo 清理时无障碍会失效（日志为 `single-cleaner`），因此听写运行期间的前台服务和最近任务隐藏仍用于保护服务。

需要说明的是，直达详情页是兼容性处理，并没有改变 vivo 的系统策略：官方 FAQ 说明 Android 15 起侧载应用的无障碍等属于受限权限，公开案例也显示 OriginOS 会清空侧载应用的无障碍服务。用户从系统设置手动进入无障碍页面时，语流仍可能被清空；长期合规路径是上架 vivo 应用商店 / 取得白名单，或在 vivo 上改用系统语音输入法。

Android 15 与 Android 13 的 AOSP 模拟器验证了标准流程：无障碍列表及系统确认、悬浮窗应用页、麦克风弹窗、电池优化确认框，以及听写运行时最近任务不显示语流；Android 13 模拟器上后台权限卡片只出现「电池优化」，不会显示不存在的「自启动」。新增的荣耀 / ColorOS / 魅族自启动入口、三星电池入口、ColorOS 动态扫描和电池优化已授权跳过逻辑尚未在各厂商真机上验证，需要云真机阶段逐项确认。

Android 13+ 在无障碍未连接时自动回退为剪贴板模式：`HomeState` 增加 `CLIPBOARD` / `CLIPBOARD_READY` / `CLIPBOARD_LISTENING` / `CLIPBOARD_FINISHING` 状态，`DictationService` 不再依赖 `EditorSession`，识别结束后将最终文本写入剪贴板（Android 13+ 标记为敏感内容），并在悬浮窗旁显示「内容已录入剪贴板」，停留 1 秒后用 300ms 淡出（`PadNotice`）；无障碍连接时仍使用直接输入。主机测试覆盖状态机；Android 15 模拟器通过设备端无声测试（`am instrument -e models clipboard`）注入内置 PCM，验证了识别完成后写入剪贴板、提示出现并渐隐、待命与息屏恢复；真机语音实测仍需在真机上完成。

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
