# 语流 Android 正式发布手册

本手册说明 [三平台联合发布](../docs/07-release.md) 中 Android 安装包的签名、验收和交付。Android 自己维护平台版本；签名工作流只构建和签名，不创建 Release。

## 1. 确认授权、版本和源码

- 核实本次联合发布的授权，确认 Android 目标版本、仓库和渠道。仅构建、测试或写文档不授权公开发布；向 `main` 推送另需本次明确许可。不要顺手提交工作区里的其他改动。
- Android 安装包发生变化才修改 [AndroidManifest.xml](app/src/main/AndroidManifest.xml) 中的 `versionName` 和 `versionCode`。升版时 `versionCode` 必须大于已公开 Android 包的值，例如从 `0.3.0`（`3`）升级到 `0.3.1`（`4`）。保持包名 `io.yuliu.mobile` 和正式签名证书不变。Android 版本不变时，随同批提供此前通过验证的正式包及原摘要。
- 确认待发布的代码已在远端 `main` 并记录完整提交 SHA。检查目标标签、同名草稿和既有发布；有冲突先回读，不覆盖现有版本或移动标签。发布标签必须指向实际签名的提交，不追随发布时最新的 `main`。
- 按 [Android 验证说明](README.md#验证需独立设备同意) 回归。区分主机断言、隔离模型测试、真实麦克风和实际跨应用直写；记录未覆盖项。不要用 `uiautomator dump` 判断直写就绪，它会临时抑制无障碍服务。需要模型回归时用独立数据空间，不更改用户权限、模型卡或安装。

## 2. 构建和签名

1. 打开 [GitHub Actions → Android signed APK](https://github.com/Keye3Tuido/yuliu/actions/workflows/android-sign.yml)，选择 **Run workflow → main**。保存运行链接或 ID，确认 `headSha` 是要发布的提交。
2. 等 `build` 成功，核对该次候选的版本、架构、依赖、模型、工作流差异与产物摘要。构建与签名在不同运行器上，只有 `release` 环境的签名步骤接触正式密钥。
3. 请仓库所有者在**同一次运行**点 **Review deployments → release → Approve and deploy**。等待时提供运行链接，不替代审批、不绕过环境保护、不重复触发。日志不输出密钥、口令或临时下载地址的签名参数。
4. 回读同一次运行的审批及作业结论。只有 `build`、`sign` 都成功，才把 `android-signed` 中的 `Yuliu-Android-arm64.apk` 作为发行产物。正式归档保留 3 天，签名前候选 `android-candidate` 保留 1 天；尽早下载两份做对照。候选和本地开发签名包均不分发。

可用以下只读命令核对运行和归档摘要，`RUN_ID` 是批准的那次运行：

```sh
gh run view "$RUN_ID" -R Keye3Tuido/yuliu --json headSha,status,conclusion,jobs,url
gh api "repos/Keye3Tuido/yuliu/actions/runs/$RUN_ID/artifacts" --jq '.artifacts[] | {name,digest,size_in_bytes,expired}'
```

## 3. 验证 APK 和分发材料

- **归档不等于 APK。** Actions 的 `digest` 是归档摘要，先核对归档，再用 SDK Build Tools 检查解出的正式 APK：

  ```sh
  apksigner verify --print-certs Yuliu-Android-arm64.apk
  zipalign -c -P 16 4 Yuliu-Android-arm64.apk
  aapt dump badging Yuliu-Android-arm64.apk
  ```

- **正式证书 SHA-256**：`121d3fc4309bd1e48a463af5aa7ca49ded530e0e2e797f2f3c18d2a8365b3385`。同时对照[签名工作流](../.github/workflows/android-sign.yml)固定的指纹，核对包名、版本、SDK 和 ABI。当前为 Android 10 及以上（最低 SDK 29）和 ARM64（`arm64-v8a`）；以后以该版经审核的清单为准。
- 按条目名称与解压后 SHA-256 比对候选和正式 APK，签名之外的文件应完全一致。只排除真实签名条目，不忽略整个 `META-INF`。核对内置模型与源码清单，排除测试音频、签名材料和不应随包分发的文件。
- 按实际打包组件附原版许可证和公告。当前范围是语流 MIT、X-ASR 模型、sherpa-onnx、ONNX Runtime（含第三方公告）、llama.cpp 及相应第三方许可。可参考[依赖许可证清单](../docs/05-licenses.md)，但不要用清单代替上游许可原文。0.4.0 起 Qwen 与 SenseVoiceSmall 权重也在包内。确认七个模型文件均按 DEFLATE 压缩，解压后 X-ASR 和 Qwen 与桌面清单摘要一致，SenseVoiceSmall 与构建脚本中固定的五语版本摘要一致；分发时附 [来源](licenses/models-NOTICE.txt)、[SenseVoiceSmall 授权与署名](licenses/SenseVoice-MODEL_LICENSE.md) 和 [Apache-2.0 全文](licenses/models-Apache-2.0.txt)。
- 确认 APK 内的 `assets/THIRD-PARTY.md` 和 `assets/licenses/` 与源文件一致。将签名产物原样复制为 `Yuliu-Android-v<版本>-arm64.apk`，核对字节一致；外部清单直接记录 APK 摘要。不要重打包、重新签名或另套 ZIP。

发布说明写明兼容系统、ABI、功能变更、实际测试范围和已知限制。注明正式包不能覆盖开发签名版；卸载开发版会删除应用内数据和模型。只实测过同源码开发包时，不宣称正式包已上机实测。

## 4. 交付给联合发布批次

1. 将 Android 正式 APK、外部摘要、本平台版本、`versionCode`、签名运行链接与实际源码 SHA 纳入联合发布批次。换用新批次不会改变 Android 的版本判定。
2. 不把 Android 签名完成当作联合发布完成，等 macOS 和 Windows 包也核验通过，再按[联合发布手册](../docs/07-release.md#发一批正式版本)公开。
3. 回读 Android 下载和版本映射，确认它指向本次校验过的包；版本未推进时，已有同版本客户端不应更新。保留历史 Android 独立发布和旧桌面客户端依赖的下载路径。

## 异常恢复

| 现象 | 处理方式 |
|---|---|
| 等待签名审批 | 保留原运行链接，请仓库所有者审核；不跳过保护环境、不改用开发签名包。 |
| 产物下载超时 | 回读原运行和归档状态，核对现有文件大小及摘要，只重试必要的下载。摘要未匹配的归档不使用。若已过期，说明需要重新走构建与审批。 |
| 草稿上传或公开请求结果不明 | 先按标签或 Release ID 回读草稿、资产和公开状态；确定未生效才补缺失操作。不重复建发布、不删除公开标签或覆盖同版本附件。 |
| 证书、模型、标签或资产摘要不符 | 停止公开发布并报告证据。已公开版出现问题时不静默覆盖；由维护者决定处置后，以递增的版本号发布修复。 |

历史样例：[Android 0.3.0 独立发布](https://github.com/Keye3Tuido/yuliu/releases/tag/android-v0.3.0) · [对应签名运行](https://github.com/Keye3Tuido/yuliu/actions/runs/51941681886)。该版用于签名和附件核验参考；后续按联合发布规则执行。
