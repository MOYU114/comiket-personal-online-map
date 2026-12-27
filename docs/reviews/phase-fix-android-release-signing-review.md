---
phase: fix-android-release-signing
scope: offline
scope_exempt:
  - path: .github/workflows/ci-release.yml
    reason: 在 android-apk 发布流水线中注入 Release 签名、版本标签硬门禁与临时 keystore 清理
  - path: scripts/agent_guard.py
    reason: 在 check-privacy 中补充拦截 Android 密钥文件（*.jks/*.keystore/*.p12/android-signing.env）
  - path: .gitignore
    reason: 忽略 Android 签名密钥文件防止误入库
screenshots_exempt: 仅调整 Android Release 签名打包脚本、CI 流水线与密钥防泄漏门禁，无前端页面或视觉改动
specs:
  - specs/fix-android-release-signing
branch: test/integration
reviewed_commit: 37bd898bf4d58afd3e39d2a2cd4782bd98664c1e
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-27T16:32:00+08:00
---

# 评审记录：Android Release 正式签名与发布门禁（fix-android-release-signing）

## 1. 背景与根因
- 实机（vivo / OriginOS V-Appstore 安装器）安装 `v1.0.0` GitHub Release 附件 `comiket-planner-v1.0.0-android.apk` 时报错：
  > `App not installed as package appears to be invalid. The APK is missing the developer certificate.`
- 核验原包确认此前 `mobile/scripts/setup-android.sh` 与 `.github/workflows/ci-release.yml` 仅执行 `./gradlew assembleDebug`，产物为 `android:debuggable="true"` 且使用随机 `CN=Android Debug` 调试证书。

## 2. 变更摘要
- **Gradle Release 签名脚本（`mobile/scripts/release-signing.gradle`）**：读取签名环境变量配置 `signingConfigs.release`（显式开启 `enableV1Signing`、`enableV2Signing`、`enableV3Signing`），支持按 `ANDROID_VERSION_NAME` / `ANDROID_VERSION_CODE` 同步版本号，签名参数残缺或 keystore 不存在时抛出 `GradleException` 快速失败。
- **构建与验签脚本（`mobile/scripts/setup-android.sh`）**：支持 `release` / `debug` 双模式，幂等挂载 `release-signing.gradle`；Release 模式下构建 `assembleRelease`，调用 `apksigner verify --verbose --print-certs`（或回退 `jarsigner` + `keytool`）校验 v1/v2/v3 全方案通过且严禁出现 `CN=Android Debug`，并支持 `APK_OUTPUT_PATH` 输出。
- **CI 发布流水线（`.github/workflows/ci-release.yml`）**：
  - 新增 `Prepare Android Signing & Release Metadata` 步骤：密钥全部通过 `env:` 传递（不写入 `$GITHUB_ENV`，不在脚本内插值）；`refs/tags/v*` 标签缺密钥直接失败阻断发布；从 `vX.Y.Z` 派生 `versionName` / `versionCode`；解码 keystore 至 `$RUNNER_TEMP/android-release.jks`（`0600`）。
  - 新增 `if: always()` 清理步骤删除临时 keystore。
  - Release 附件改为 `${{ steps.signing.outputs.apk_path }}`（`comiket-planner-<tag>-android.apk`）。
- **隐私与文档（`.gitignore`、`scripts/agent_guard.py`、`docs/deployment.md`）**：新增 `*.jks` / `*.keystore` / `*.p12` / `android-signing.env` 忽略与 `check-privacy` 拦截规则，更新部署指南 Android 构建说明。
- **回归测试（`tests/test_ci_workflow.py`、`tests/test_agent_guard.py`）**：补齐脚本语法、Gradle 契约、快速失败防呆、CI 签名准备步骤三场景实测（标签缺密钥失败 / 标签有密钥解码与版本派生 / 非标签无密钥回退 Debug）以及 keystore 隐私拦截测试。

## 3. 核验结果
- 定向单测 `tests/test_ci_workflow.py`、`tests/test_agent_guard.py`、`tests/test_m3_android_offline.py`：**42/42 通过**。
- GitHub Actions 实机打包与双环境全量验证（Run `52081028575`）：
  - `verify (with-pymupdf)` / `verify (without-pymupdf)`：全量通过。
  - `android-apk`：`assembleRelease` 打包与 `apksigner verify` 通过（v1/v2/v3 均为 `true`），实测产物 `comiket-planner-release-android.apk`（12.94 MB）证书为 `CN=Comiket Planner, OU=Mobile, O=Comiket Planner Open Source, L=Tokyo, C=JP`（X.509 v3，非 `CN=Android Debug`），`AndroidManifest.xml` 无 `debuggable`。
- 仓库治理门禁：`check-privacy`、`check-spec specs/fix-android-release-signing`、`check-branch` 全绿；无任何密钥或个人信息入库。
