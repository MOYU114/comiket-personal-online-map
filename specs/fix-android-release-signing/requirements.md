# 需求文档：Android Release 正式签名与发布门禁（fix-android-release-signing）

## 1. 背景与问题
- 此前 `mobile/scripts/setup-android.sh` 与 `.github/workflows/ci-release.yml` 仅执行 `./gradlew assembleDebug`，打出的 APK 带 `android:debuggable="true"`，且使用 Gradle 临时随机生成的 `CN=Android Debug` 调试证书。
- 在实机（如 vivo / iQOO OriginOS / V-Appstore 安装器）安装 `v1.0.0` Release 附件 APK 时，系统直接拒绝安装并提示：
  > `App not installed as package appears to be invalid. The APK is missing the developer certificate.`
- 此外，每次 CI 运行都会生成不同的随机 `debug.keystore`，导致已安装用户后续无法覆盖升级。

## 2. 目标
1. **正式 Release 签名打包**：支持通过外部 Keystore 环境变量构建 `assembleRelease` APK，关闭 `debuggable`，同时启用 APK Signature Scheme **v1 + v2 + v3** 签名，兼容 vivo / OriginOS 等严格机型安装器。
2. **版本同步与可覆盖升级**：支持通过 `ANDROID_VERSION_NAME` / `ANDROID_VERSION_CODE` 同步 Git Tag 版本号（如 `v1.0.1` → `versionName="1.0.1"`, `versionCode=10001`），配合固定 Release Keystore 支持平滑覆盖升级。
3. **CI 强门禁与安全清理**：
   - 推送 `v*` 版本标签时若缺少签名 Secrets（`ANDROID_KEYSTORE_BASE64`、`ANDROID_KEYSTORE_PASSWORD`、`ANDROID_KEY_ALIAS`、`ANDROID_KEY_PASSWORD`），CI 必须直接报错失败，严禁静默发布未签名或 Debug 签名包。
   - `main` / `workflow_dispatch` 触发时，配置了 Secrets 则构建正式签名 Release APK；在无 Secrets 的第三方 Fork 中回退 Debug APK 并打印提示。
   - 临时解码的 Keystore 文件写入 `$RUNNER_TEMP`，构建结束后（含失败场景）自动清理；严禁将 Keystore 或口令提交进 Git。
4. **构建后签名自检**：`setup-android.sh` 在 Release 模式下构建完成后自动校验 APK 签名有效性，并强制断言签发者不包含 `CN=Android Debug`。
5. **仓库防泄漏门禁**：在 `.gitignore` 与 `scripts/agent_guard.py` 中补充 `*.jks`、`*.keystore`、`*.p12`、`android-signing.env` 拦截规则。

## 3. 非目标
- 不将任何 `.jks` / `.keystore` / 私钥或个人身份信息提交至仓库。
- 不修改应用业务逻辑与前端界面（本单为纯 Android 构建/签名/CI 工程修复，`screenshots_exempt`）。
- 不接入 Google Play / 厂商应用商店自动上架流程。

## 4. 验收标准
- [ ] `mobile/scripts/release-signing.gradle` 正确注入 `signingConfigs.release`（`enableV1Signing` / `enableV2Signing` / `enableV3Signing`）与可选版本号覆盖，且在密钥信息残缺时快速失败。
- [ ] `mobile/scripts/setup-android.sh` 支持 `release` / `debug` 双模式，Release 模式输出 `app-release.apk` 并完成 `apksigner` / `jarsigner` 签名与非 Debug 证书校验。
- [ ] `.github/workflows/ci-release.yml` 在配置 Secrets 时产出签名 Release APK，在 `refs/tags/v*` 下缺失 Secrets 硬失败，并以 `comiket-planner-<tag>-android.apk` 附着到 GitHub Release，且始终清理临时 keystore。
- [ ] `.gitignore` 与 `scripts/agent_guard.py check-privacy` 拦截 `*.jks` / `*.keystore` / `*.p12` / `android-signing.env`。
- [ ] 自动化测试覆盖脚本语法、Gradle 配置契约、CI Workflow 门禁契约及隐私检查，且通过 GitHub Actions 实际跑通 `android-apk` 签发与验签。
