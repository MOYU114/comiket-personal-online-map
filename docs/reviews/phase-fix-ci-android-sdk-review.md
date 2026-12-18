---
phase: phase-fix-ci-android-sdk
specs:
  - specs/fix-ci-android-sdk
branch: test/integration
reviewed_commit: 06df2093e08f1399f3616c5463817fc9aa54017f
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T00:47:50+08:00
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

### Round 1 · Claude 审查（2026-12-19）

审核基线: 06df2093e08f1399f3616c5463817fc9aa54017f

结论：**APPROVED_TERMINATE**。

- 基线：基于 main `3334b68`，与最新 main `5a44151` 合并无冲突。全量测试在本机 Python 3.9 和 3.14 下均 OK。
- **Python 3.12+ 浮点问题（已复现）**：在修复前的 main 上用 Python 3.14 跑 `tests.test_m12_cell_highlight` → **FAILED**；本单上用 Python 3.14 跑全量 92 个测试 → **OK**。根因描述正确：3.12 起内置 `sum()` 对浮点用补偿求和，和 JS `reduce((a,b)=>a+b,0)` 的逐个累加在舍入临界点差 1 个 ULP；`_ieee_sum` 从 0.0 开始按顺序累加，与 JS 写法完全一致。
- **Action 版本（逐个核实）**：`actions/checkout@v6`、`setup-python@v6`、`setup-node@v6`、`setup-java@v5`、`upload-artifact@v6`、`softprops/action-gh-release@v3` 这些标签在上游都存在，且 `action.yml` 都是 `node24`。
- 本分支在 GitHub 上的 CI：`verify` 作业 **success**；`android-apk` 作业按工作流条件只在 main/版本标签/手动触发时运行，所以这次被跳过。

非阻塞提醒：
1. **安卓安装包构建本身还没有在 GitHub 上实际跑过**。新的 SDK 初始化脚本逻辑我读过没有问题（找 `cmdline-tools` 下的 `sdkmanager`、导出环境变量、接受许可、失败时明确报错），但要等合入 main 后的第一次 CI 才能确认。合入后请看一眼 Actions 里的 `android-apk` 是否变绿；不绿把日志发我。
2. `sdkmanager --licenses` 失败时，默认 `bash -e` 会在走到自定义报错前就退出，效果同样是失败，只是提示信息不同，不影响。

#### 合入说明（给 jing）
- **改了什么**：
  - 修好 GitHub 自动构建：原来用来准备安卓 SDK 的第三方插件已停止维护，在 GitHub 新环境里直接报错，安卓安装包一直构建不出来；现在改成直接用 GitHub 机器上自带的安卓 SDK。其余几个官方插件也升级到新版本，消除过期警告。
  - 修好一个只在新版 Python 上出现的测试失败：M12 半格序号位置的计算，在 Python 3.12 以上和网页端的结果会差最后一位小数，导致自动检查不通过、安卓构建被连带跳过。现在两边算法完全一致。
- **为什么**：GitHub 上的自动检查一直是红的，安卓安装包也没产出。
- **影响范围**：GitHub 自动构建配置、后端一处数值计算（只影响序号标签位置的第 4 位小数，肉眼看不出）。**不需要专门重新部署**，下次部署时一起带上即可。
- **风险**：低。安卓构建这一步要合入 main 后才会真正运行一次。
- **测试**：本机 Python 3.9 和 3.14 全量通过；我在修复前用 Python 3.14 复现了失败，修复后通过；GitHub 上本分支的 `verify` 已变绿。
- **合入后要做的**：去 GitHub 的 Actions 页面看 main 上这次构建的 `android-apk` 是否成功、有没有生成安装包。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

（待 Claude 审查意见后按需补充。）

### 主管终审 · 2026-12-19 00:47（看板按钮）
jing 于 2026-12-19 00:47 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
