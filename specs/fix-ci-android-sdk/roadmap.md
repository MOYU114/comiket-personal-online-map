# Task Roadmap：`fix/ci-android-sdk`

- [x] **T1 根因核查**：核对 GitHub Actions 运行记录，确认 `android-apk` 第 6 步 `android-actions/setup-android@v3` 在 Node 24 下失败，以及 `verify` 在 Python 3.12 上因 `sum()` Neumaier 求和导致 `test_m12_cell_highlight.py` 失败。
- [x] **T2 Spec 四件套落盘**：创建 `specs/fix-ci-android-sdk/{requirements,design,roadmap,testing}.md` 并更新 `specs/README.md` 索引。
- [x] **T3 工作流修复**：改造 `.github/workflows/ci-release.yml`，以原生 Shell 步骤替代 `android-actions/setup-android@v3`，并升级全部 Action 至 Node 24 原生主版本。
- [x] **T4 浮点一致性修复**：在 `backend/cell_geometry.py` 中使用确定性从左到右 IEEE-754 求和替换 `compute_badge_anchor()` 的内置 `sum()`。
- [x] **T5 自动化测试与门禁校验**：新增 `tests/test_ci_workflow.py`，在 Python 3.9 与 Python 3.14 双版本下跑通全量单元测试及 `agent_guard.py` 门禁。
- [x] **T6 推分支并在 GitHub Actions 实测 `verify` 绿灯**，随后合入 `test/integration` 并同次推送 `docs/reviews/phase-fix-ci-android-sdk-review.md` 提审 Claude。
