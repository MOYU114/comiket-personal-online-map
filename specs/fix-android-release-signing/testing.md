# 测试文档：Android Release 正式签名与发布门禁（fix-android-release-signing）

## 1. 测试计划
1. **脚本语法与静态契约校验**（`tests/test_ci_workflow.py`）：
   - `bash -n mobile/scripts/setup-android.sh` 语法通过。
   - `mobile/scripts/release-signing.gradle` 包含 `enableV1Signing`、`enableV2Signing`、`enableV3Signing`、缺失变量快速失败（`GradleException`）与 `ANDROID_VERSION_NAME`/`ANDROID_VERSION_CODE` 支持。
   - `.github/workflows/ci-release.yml` 所有 bash 步骤通过 `bash -n`，校验版本标签缺失 Secrets 必失败、`if: always()` 清理 keystore、Secrets 仅经 `env:` 传递。
2. **脚本防呆行为测试**（`tests/test_ci_workflow.py`）：
   - `ANDROID_BUILD_TYPE=release` 但未提供 keystore 或文件不存在时，`setup-android.sh` 快速退出非零且给出明确报错。
3. **隐私门禁回归测试**（`tests/test_agent_guard.py`）：
   - 校验 `*.jks`、`*.keystore`、`*.p12`、`android-signing.env` 被 `check-privacy` 拦截。
4. **全量双环境单测与 GitHub Actions 实机打包验签**：
   - 本地执行 `python3 scripts/agent_guard.py run-tests --env both`。
   - 推送分支后触发 `gh workflow run ci-release.yml --ref fix/android-release-signing`，验证真实 `assembleRelease` 与 `apksigner verify --verbose --print-certs` 通过（v1/v2/v3 签名完整且非 `CN=Android Debug`）。

## 2. 执行记录
- **定向回归测试**：`python3 -m unittest tests/test_ci_workflow.py tests/test_agent_guard.py tests/test_m3_android_offline.py -v` → **42/42 通过**（覆盖 `bash -n`、`release-signing.gradle` 契约、`setup-android.sh` 缺失变量/不存在文件/非法模式快速失败、`ci-release.yml` 标签缺密钥硬门禁/有密钥解码与版本号派生/无密钥 Fork 回退、密钥文件隐私拦截）。
- **治理门禁**：`check-privacy`、`check-spec specs/fix-android-release-signing`、`check-branch` 全部通过。
- **GitHub Actions 实机打包与双环境回归**（Run `52081028575`，基于提交 `c800087`）：
  - `verify (with-pymupdf)`：通过（全量 unittest + node 检查，Python 3.12）
  - `verify (without-pymupdf)`：通过（全量 unittest + node 检查，Python 3.12）
  - `android-apk`：`assembleRelease` 构建并验签通过：
    - `Verified using v1 scheme (JAR signing): true`
    - `Verified using v2 scheme (APK Signature Scheme v2): true`
    - `Verified using v3 scheme (APK Signature Scheme v3): true`
    - 证书：`CN=Comiket Planner, OU=Mobile, O=Comiket Planner Open Source, L=Tokyo, C=JP`（X.509 v3，RSA 2048，SHA256withRSA，有效期至 2054-05-14，非 `CN=Android Debug`）
    - `AndroidManifest.xml` 实测 `debuggable: False`，体积 12.94 MB，临时 keystore 已在 `if: always()` 步骤清理。
