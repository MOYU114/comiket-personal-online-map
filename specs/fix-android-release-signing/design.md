# 详细设计：Android Release 正式签名与发布门禁（fix-android-release-signing）

## 1. 架构与模块改动

### 1.1 Gradle 签名扩展脚本（`mobile/scripts/release-signing.gradle`）
由于 `mobile/android/` 由 `npx cap add android` 在构建期动态生成且不入库，采用独立受控脚本 `mobile/scripts/release-signing.gradle`，由 `setup-android.sh` 在 `android/app/build.gradle` 末尾幂等追加 `apply from: "../../scripts/release-signing.gradle"`：

- **版本号覆盖（可选）**：
  - 读取环境变量 `ANDROID_VERSION_NAME`（非空时设置 `android.defaultConfig.versionName`）。
  - 读取环境变量 `ANDROID_VERSION_CODE`（正整数时设置 `android.defaultConfig.versionCode`）。
- **Release 签名配置**：
  - 仅当 `ANDROID_BUILD_TYPE == "release"` 或提供了任意签名环境变量（`ANDROID_KEYSTORE_PATH` / `ANDROID_KEYSTORE_PASSWORD` / `ANDROID_KEY_ALIAS` / `ANDROID_KEY_PASSWORD`）时激活。
  - 若四项变量任一缺失或 `ANDROID_KEYSTORE_PATH` 指向文件不存在，直接抛出 `GradleException`，杜绝静默产出未签名 `app-release-unsigned.apk`。
  - 配置：
    ```groovy
    android {
        signingConfigs {
            release {
                storeFile ksFile
                storePassword ksPass
                keyAlias aliasName
                keyPassword keyPass
                enableV1Signing = true
                enableV2Signing = true
                enableV3Signing = true
            }
        }
        buildTypes {
            release {
                signingConfig signingConfigs.release
            }
        }
    }
    ```

### 1.2 构建与验签脚本（`mobile/scripts/setup-android.sh`）
- **模式判定**：
  - 若 `ANDROID_BUILD_TYPE=release` 或 `ANDROID_KEYSTORE_PATH` 非空 → 进入 `release` 模式；否则默认 `debug` 模式（保留本地开发者零配置一键调试能力）。
  - `release` 模式下先在 Shell 层校验 4 个环境变量与 keystore 文件可读性。
- **幂等挂载 Gradle 脚本**：
  - 在 `npx cap sync android` 之后检查 `android/app/build.gradle` 是否已含 `apply from: "../../scripts/release-signing.gradle"`，未包含则追加一行。
- **Gradle 构建与产物输出**：
  - `release`：`./gradlew assembleRelease`，检查 `mobile/android/app/build/outputs/apk/release/app-release.apk`。
  - `debug`：`./gradlew assembleDebug`，检查 `mobile/android/app/build/outputs/apk/debug/app-debug.apk`。
  - 若设置了 `APK_OUTPUT_PATH`，将构建产物复制到该目标路径（便于 CI 统一命名与上传）。
- **构建后签名自检（`release` 模式强制执行）**：
  - 优先在 `$ANDROID_HOME/build-tools/*` 中查找最新 `apksigner` 执行 `verify --verbose --print-certs`，确认返回码为 0 且同时包含 v1/v2/v3 签名。
  - 若环境无 `apksigner`，回退 `jarsigner -verify` + `keytool -printcert -jarfile`。
  - 强制断言证书 Subject 不包含 `CN=Android Debug`，防止误发调试签名包。

### 1.3 CI 工作流（`.github/workflows/ci-release.yml`）
- `android-apk` Job 新增 **Prepare Android Signing & Build Mode** 步骤：
  - 通过步骤 `env:` 注入 4 个 GitHub Secrets（绝不直接在 Shell 脚本中 `${{ secrets.* }}` 文本插值）。
  - 判断是否为版本标签（`refs/tags/v*`）：
    - 若标签缺失任意一个签名 Secret，直接 `exit 1` 阻断发布。
    - 从 `vX.Y.Z` 自动派生 `ANDROID_VERSION_NAME=X.Y.Z` 与 `ANDROID_VERSION_CODE=$((X*10000 + Y*100 + Z))`（非纯三段数字标签回退默认）。
  - 若全部 4 个 Secret 均存在：使用 `base64 --decode` 解码写入 `$RUNNER_TEMP/android-release.jks`（`chmod 600`），写入 `ANDROID_KEYSTORE_PATH`、`ANDROID_BUILD_TYPE=release`、`APK_STAGE_PATH` 到 `$GITHUB_ENV` / `$GITHUB_OUTPUT`。
  - 若非标签且无 Secret（例如社区 Fork）：回退 `ANDROID_BUILD_TYPE=debug` 并打印明确提示。
- 新增 `if: always()` 的 **Clean Up Temporary Android Keystore** 步骤，强制 `rm -f "$RUNNER_TEMP/android-release.jks"`。
- `Upload Android APK Artifact` 上传产物目录/统一归档路径（保留 artifact 名 `comiket-planner-android-apk` 兼容现有契约）。
- `Attach APK to GitHub Release (on version tags)` 附加签名后的 `comiket-planner-${GITHUB_REF_NAME}-android.apk`。

### 1.4 隐私与密钥防泄漏（`.gitignore`、`scripts/agent_guard.py`、`docs/deployment.md`）
- `.gitignore` 追加 `*.jks`、`*.keystore`、`*.p12`、`android-signing.env`。
- `scripts/agent_guard.py` 的 `FORBIDDEN_FILE_PATTERNS` 追加对 `*.jks`、`*.keystore`、`*.p12`、`android-signing.env` 的拦截。
- `docs/deployment.md` 第 6 节补充 Release 签名构建与 GitHub Secrets 说明。

## 2. 风险与缓解
- **Keystore 丢失风险**：本地持久化保存在仓库外的 `~/.config/comiket-planner/android-release.jks`（权限 `0600`）并同步至 GitHub Secrets，便于后续版本持续使用同一签名密钥平滑覆盖升级。
- **AGP 版本属性差异**：`@capacitor/android@6.2.0` 使用 AGP 8.2.x，`enableV1Signing` / `enableV2Signing` / `enableV3Signing` 为官方标准属性；通过 `workflow_dispatch` 在 GitHub Actions 实机验证构建与 `apksigner verify` 输出。
