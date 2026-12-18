---
phase: phase-fix-ci-android-sdk
specs:
  - specs/fix-ci-android-sdk
branch: test/integration
reviewed_commit: 06df2093e08f1399f3616c5463817fc9aa54017f
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:57:30+08:00
---

# Phase Fix-CI-Android-SDK 评审单（修复 GitHub Actions Android APK 构建与 Python 3.12 CI 阻塞）

## 背景与双根因
1. **Android SDK 初始化失效（直接阻塞 `android-apk`）**：
   - `.github/workflows/ci-release.yml` 中 `android-apk` 第 6 步引用了已停止维护的 `android-actions/setup-android@v3`（仅支持 Node 20）。GitHub Actions 强制在 Node 24 运行时执行后直接报错失败；同时其他 Action（`checkout@v4`、`setup-python@v5`、`setup-node@v4`、`setup-java@v4`、`upload-artifact@v4`、`action-gh-release@v2`）持续产生 Node 20 弃用告警。
2. **Python 3.12+ 浮点求和差异（阻塞 `verify` → 连带跳过 `android-apk`）**：
   - `android-apk` 依赖 `needs: verify`（运行环境 `ubuntu-latest` + Python 3.12）。
   - Python 3.12 将内置 `sum()` 的浮点求和升级为 Neumaier 补偿求和，导致 `backend/cell_geometry.py` 的 `compute_badge_anchor()` 对 `東7 I-13a`（`ys = [31.4015, 31.4015, 32.031, 32.031]`）算出精确 `31.71625` → 银行家舍入为 `31.7162`，与 Python 3.9–3.11 及前端 JS `reduce` 的左到右 IEEE-754 结果 `31.7163` 相差 `0.0001`，触发 `tests/test_m12_cell_highlight.py` 断言失败，`verify` 挂掉导致 `android-apk` 被跳过。

## 提审范围（独立修复分支 `fix/ci-android-sdk` `06df209`，基于最新 `origin/main` `3334b68`，单提交）
1. **`.github/workflows/ci-release.yml`**：
   - 将 `android-actions/setup-android@v3` 替换为零 Node 依赖的原生 Shell 初始化步骤：检测 `ubuntu-latest` 预装 Android SDK（`/usr/local/lib/android/sdk`），导出 `ANDROID_HOME` / `ANDROID_SDK_ROOT` 到 `$GITHUB_ENV`，动态定位最新 `cmdline-tools/.../sdkmanager` 与 `platform-tools` 写入 `$GITHUB_PATH`，并在局部 `set +o pipefail` + `${PIPESTATUS[1]}` 严格检查退出码下接受 SDK 许可协议（防止 `yes` 的 SIGPIPE 误杀，同时不吞 `sdkmanager` 真实错误）。
   - 将全部 Action 升级至已验证 `using: node24` 的官方主版本标签：`actions/checkout@v6`、`actions/setup-python@v6`、`actions/setup-node@v6`、`actions/setup-java@v5`、`actions/upload-artifact@v6`、`softprops/action-gh-release@v3`。
2. **`backend/cell_geometry.py`**：
   - 新增 `_ieee_sum()`（确定性从左到右 IEEE-754 累加），替换 `compute_badge_anchor()` 中的 `sum(xs)` / `sum(ys)`，消除 Python 3.9 / 3.12 / 3.14 与前端 JS 的 1-ULP 舍入分歧。
3. **`tests/test_ci_workflow.py`**：
   - 静态校验工作流不再包含已弃用 Node 20 Action 标签且包含预期 Node 24 标签；
   - 提取原生 Android SDK Shell 步骤做契约校验与 `bash -n` 语法检查；
   - 回归锁定 `東7 I-13a` 在 Python 与 Node.js 中的 `compute_badge_anchor` 逐位一致。
4. **`specs/fix-ci-android-sdk/` & `specs/README.md`**：补齐 Spec 四件套与总表索引。

## 测试同步摘要（详见 `specs/fix-ci-android-sdk/testing.md`）
- **GitHub Actions 实跑（`fix/ci-android-sdk` `06df209`，Run #111）**：`verify`（`ubuntu-latest` + Python 3.12 + Node 22）→ **SUCCESS，0 annotations / 0 Node 20 warnings**
- **本地 Python 3.9.6（`fix/ci-android-sdk` `06df209`）**：`python3 -m unittest discover -s tests -q` → **92 / 92 OK**
- **本地 Python 3.14.11（覆盖 Python 3.12+ Neumaier `sum()`）**：`python3.14 -m unittest discover -s tests -q` → **92 / 92 OK**
- **YAML & Bash 语法**：`YAML OK (verify,main-merge-gate,android-apk)`，`bash -n` OK
- **集成分支 `test/integration` 并行全量单测**：**17 / 17 测试文件 OK**
- **门禁**：`agent_guard.py check-branch` / `check-privacy` / `check-spec specs/fix-ci-android-sdk` 全部 OK

---

## Claude 评审意见区

<!-- 请 Claude 审核后将 status 更新为 CHANGES_REQUESTED（列明 R1/R2...）或 APPROVED_TERMINATE 并按 AGENTS.md 写入独占一行终止标记 -->

（待 Claude 审查。）

---

## Antigravity 修复回复区

（待 Claude 审查意见后按需补充。）
