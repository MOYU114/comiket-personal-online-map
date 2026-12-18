# 测试文档：`fix/ci-android-sdk`

## 1. 测试计划
| 用例编号 | 覆盖目标 | 验证方式 |
| :--- | :--- | :--- |
| **T-CI-1** | `.github/workflows/ci-release.yml` 不再包含 `android-actions/setup-android` 或 Node 20 旧版 Action 标签 | `tests/test_ci_workflow.py` 静态断言 |
| **T-CI-2** | `android-apk` 作业导出 `ANDROID_HOME`/`ANDROID_SDK_ROOT`、定位 `sdkmanager`、带 `PIPESTATUS` 校验接受协议并调用 `mobile/scripts/setup-android.sh` | `tests/test_ci_workflow.py` 静态断言 + Bash 语法校验 (`bash -n`) |
| **T-CI-3** | `backend/cell_geometry.py` `compute_badge_anchor` 在 Python 3.9 与 Python 3.14（含 Python 3.12+ `sum()` 行为）下均与 `static/core/cell_geometry.js` 逐位一致 | `tests/test_m12_cell_highlight.py` + `tests/test_ci_workflow.py` 双版本 Python 实跑 |
| **T-CI-4** | GitHub Actions 远端 `verify`（`ubuntu-latest` + Python 3.12 + Node 22）实测全绿且无 Node 20 弃用警告 | 推送 `fix/ci-android-sdk` 后检查 GitHub Actions API 状态与 Check Run 注解 |
| **T-CI-5** | 仓库治理与隐私门禁 | `agent_guard.py check-branch`、`check-privacy`、`check-spec specs/fix-ci-android-sdk` |

## 2. 测试执行记录

### Round 1（2026-12-18 · `fix/ci-android-sdk`）
- **YAML 语法校验**：`ruby -ryaml -e 'YAML.load_file(".github/workflows/ci-release.yml")'` → `YAML OK, jobs=verify,main-merge-gate,android-apk`
- **Bash 语法校验**：`bash -n` 校验原生 Android SDK 初始化脚本 → `OK`
- **治理与隐私门禁**：
  - `python3 scripts/agent_guard.py check-branch` → `OK`
  - `python3 scripts/agent_guard.py check-privacy` → `OK`
  - `python3 scripts/agent_guard.py check-spec specs/fix-ci-android-sdk` → `OK`
- **全量单测（Python 3.9.6）**：`python3 -m unittest discover -s tests -q` → **92 / 92 OK**（含新增 `tests/test_ci_workflow.py` 3 项回归用例）
- **全量单测（Python 3.14.11，覆盖 Python 3.12+ Neumaier `sum()` 语义）**：`python3.14 -m unittest discover -s tests -q` → **92 / 92 OK**（修复前 `test_m12_cell_highlight.py` 在 `東7 I-13a` 失败，修复后全绿）
