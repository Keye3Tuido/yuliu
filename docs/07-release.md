# 语流三平台联合发布手册

**每批正式发布同时提供 macOS、Windows 和 Android 三个平台的安装包；三个平台各自维护版本号。** 发布批次只描述“这一批有哪些包”，不代表任何客户端的版本。客户端只在本平台的正式版本高于本机已安装版本时提示或执行更新。

## 发布与更新规则

- 更新某个平台的安装包时，只推进该平台的版本。未变化的平台保留版本号，随同一批提供上次已经发布并验证过的原安装包及摘要。不用相同平台版本号分发内容不同的安装包，也不为了凑齐三个版本而给未变化的平台升版。
- Android 同时维护用户可见的 `versionName` 和单调递增的 `versionCode`；实际升级判定以本平台 `versionCode` 为准。macOS、Windows 各自比较本平台应用版本，不读取其他平台的版本来判断“有更新”。
- 更新信息必须能按平台和架构定位到对应版本、安装包和校验摘要；同批发布也应记录各包的源码提交。客户端不得使用发布批次编号、GitHub 标签、发布时间、附件变动或别的平台版本替代本平台的版本比较。找不到本平台条目或校验失败时，不提示可安装的更新，不回退去读取别的平台。

例如，下表的批次只改了 macOS。Windows 和 Android 的已有用户不收到升级，但新用户仍可从这批下载三个平台的安装包。

| 平台 | 上一批 | 本批 | 已在上一批版本上的客户端 |
|---|---|---|---|
| macOS | 0.3.2 | 0.3.3 | 可更新 |
| Windows | 0.3.2 | 0.3.2 | 无更新 |
| Android | 0.3.0（3） | 0.3.0（3） | 无更新 |

## 发一批正式版本

仅升级 Mac 且上一批为三端同版时，手动运行桌面工作流，启用 `build_macos`、关闭 `synchronized_release`，填写 `mac_batch`（如 `batch-2026-12-27-01`）。工作流仅在主仓库 main 上组装草稿：校验上一版清单和 Windows、Android 原包摘要，保留原包版本及来源提交，加入本次构建的 Mac 包。草稿五件校验通过后再核对并公开。

仅升级 Android 时（包括 Android 版本追平当前 Latest 桌面版本的情况），先只推进 AndroidManifest 的 `versionName` 与 `versionCode`（必须高于当前 Latest 中的 Android 版本或 versionCode），准备 `docs/releases/batch-YYYY-MM-DD-NN.md`，再手动运行 Android 签名工作流，关闭 `synchronized_release` 并填写 `android_batch`（如 `batch-2026-12-28-02`）。工作流复用当前 Latest 的 Windows、macOS 原包及摘要，加入本次正式签名 APK；草稿五件校验通过后再核对并公开为 Latest。

仅升级 Windows 与 macOS 时，同时推进 `MACOS_VERSION`、`WINDOWS_VERSION` 和 pyproject 版本，准备 `docs/releases/vX.Y.Z.md`，手动运行桌面工作流，启用 `build_macos`、关闭 `synchronized_release` 并填写 `desktop_batch=vX.Y.Z`。Windows 和 macOS 重新构建，Android 复用当前 Latest 的已发布原包及摘要；草稿五件校验通过后核对并公开为 Latest。

三端同版本重建时，提交前先用 Python 3.11+ 执行 `python scripts/release_preflight.py v0.4.2 6 --remote`（替换目标标签和 Android versionCode）。检查三个平台版本、包元数据、发布说明和已有标签及草稿，任何失败先处理。此命令只读，分平台复用旧包的批次仍按下方清单核实。

推送后先等同一提交的 CI 全绿，再触发桌面双平台及 Android 工作流。确认两次构建和发布工作流使用同一 main 提交。草稿校验只轮询读取，若上传后失败先核对已有草稿、五个附件及摘要，不重复创建或覆盖。

1. 在发布前确认三平台各自的上次版本、本次版本、变更与来源提交，明确哪些包重建，哪些沿用；核实发布授权和目标渠道。
2. 收齐三个正式包和摘要。桌面构建参考[现有桌面工作流](../.github/workflows/release.yml)，安卓按[正式签名手册](../android/RELEASE.md)操作。平台各自构建、验证、审批；在三平台都准备好之前，不对外宣布这批发布完成。
   - 桌面工作流在打包前准备三模型和平台运行时，验证 EXE 与解压后的应用内资源。桌面包最大 1536 MiB；Mac 解压条目累计不超过 2 GiB。发布说明须提示受 512 MiB 上限影响的旧版用户手动升级一次。
3. 准备联合发布说明，列出三平台版本、下载和校验信息，并标明无版本变化的平台。发布前演练至少两个场景：仅一个平台升版时另外两个不更新；缺少本平台条目时不误报更新。
4. 公开后回读三个下载和对应版本，确认索引中的平台、架构、版本、摘要与实际包一致。保留前一个兼容的发布和下载路径。只完成签名、草稿或部分平台时，报告实际状态，不记为一批完成。

## 0.4.0 起的发布和更新入口

- [桌面版本](../src/yuliu/__init__.py)由 `MACOS_VERSION` 和 `WINDOWS_VERSION` 分别控制，Mac 包的两个版本字段从前者读取。Python 工程版本不是客户端更新判据。Android 单独维护 [versionName 和 versionCode](../android/app/src/main/AndroidManifest.xml)。
- 按本次批准的提交，从 `main` 手动运行[桌面工作流](../.github/workflows/release.yml)，云端构建 Mac 时勾选 `build_macos`；单独运行 [Android 签名工作流](../.github/workflows/android-sign.yml)。核对运行的 `headSha`。两项工作流都不创建公开版本；等 Android 的 `release` 环境审批和正式签名完成。
- **本机构建 Mac**：在 Apple Silicon 上使用同一源码和桌面工作流的模型、打包、解压验签步骤，核对架构、两个版本字段及包内资源。桌面任务取消勾选 `build_macos`。通过 `--remote` 预检后以完整提交创建未打标签的草稿，使用本批发布说明，只上传已核验的 `Yuliu-macOS-arm64.zip`。将本机计算的 ZIP SHA-256 填入联合发布的 `local_mac_sha256`。工作流核对提交、草稿唯一附件及下载摘要，再补齐其余四件。若已有额外附件，先查验，不重复上传。
- 逐一核验来源、签名、包内版本、架构与许可证。将 `Yuliu-macOS-arm64.zip`、`Yuliu-Windows-x64.exe`、`Yuliu-Android-v<版本>-arm64.apk` 放到同一暂存目录。Android 正式 APK 不再外套 ZIP；首批切换时提醒 0.4.0 和 0.4.1 用户从发布页手动升级。以下变量代表实际批次、平台版本和已核验的完整源码提交。

```sh
python scripts/prepare_release.py "$TAG" "$STAGE" --macos "$MAC_VERSION" "$MAC_SHA" --windows "$WIN_VERSION" "$WIN_SHA" --android "$ANDROID_VERSION" "$ANDROID_CODE" "$ANDROID_SHA"
```

- [组装脚本](../scripts/prepare_release.py)只计算大小和 SHA-256，不代替签名与版本核验。把三包、`platform-versions.json`、`SHA256SUMS.txt` 一起上传到同一草稿，目标是完整提交。逐一比对五个附件的名称、大小和 GitHub 摘要，再公开为正式版并将该批设为 Latest。回读最新标签及其目标提交，确认三份下载和两份清单与本地一致。
- [桌面更新器](../src/yuliu/updates.py)与 [Android 手动检查](../android/app/src/main/java/io/yuliu/mobile/AndroidUpdates.java)读取 Latest 中经摘要校验的平台清单；仅以目标平台版本判断是否更新。缺少清单或对应条目时不升级。
- 本次使用 `v0.4.0` 和原桌面文件名，让旧桌面 0.3.2 也能发现这次更新。Android 0.3.0 需手动前往 GitHub 升级。后续平台版本不一致时使用 `batch-YYYY-MM-DD-NN`，避免旧桌面误用别的平台版本号；仍停留在 0.3.2 的用户届时需手动安装。历史标签和附件不移动、不覆盖。
