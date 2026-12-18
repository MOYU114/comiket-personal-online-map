---
phase: phase-m0-fix
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: 335b12f90796f277fa2c626df855f7b444a1b831
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T21:57:00+08:00
---

# Phase M0-Fix 评审单（治理门禁与单测 Git 环境变量隔离修复）

## 提审范围（`fix/agent-guard-git-env` `0f42110` → `test/integration` `335b12f`）
1. **根因修复 — `tests/test_agent_guard.py`**：
   - 新增 `GIT_ENV_VARS_TO_STRIP`（覆盖 `GIT_DIR`、`GIT_WORK_TREE`、`GIT_INDEX_FILE`、`GIT_OBJECT_DIRECTORY`、`GIT_COMMON_DIR`、`GIT_ALTERNATE_OBJECT_DIRECTORIES`、`GIT_PREFIX`）与 `_clean_git_env()`；
   - `_git()` 显式传入 `env=_clean_git_env()`，避免在 linked worktree `pre-push` 钩子导出 `GIT_DIR` 时，临时仓库的 `git init / config / add` 误打到真实主仓库与 worktree 索引。
2. **纵深防御 — `scripts/agent_guard.py`**：
   - 新增 `_clean_git_env()`，在 `_run_git()` 与 `check-merge` 拉起 `unittest` 子进程时统一剥离上述 Git 环境变量；
   - `install_hooks()` 生成的 `pre-push` 钩子在调用 `check-merge` 前显式执行 `unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_COMMON_DIR GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX`。
3. **回归测试与文档同步**：
   - `tests/test_agent_guard.py` 新增 `test_git_dir_env_does_not_corrupt_real_repo`：构造真实仓库与 linked worktree，将 `GIT_DIR`/`GIT_WORK_TREE`/`GIT_INDEX_FILE`/`GIT_OBJECT_DIRECTORY`/`GIT_COMMON_DIR` 全部指向该 linked worktree，再执行 `_init_temp_repo` / `_git` / `agent_guard.check_branch` / `check_privacy` / `install_hooks`，断言真实仓库 `.git/config`（无 `core.bare=true`、无 `Test Agent`）、`HEAD`、`status`、`index`、`hooks` 字节级零改动，且生成的 `pre-push` 钩子包含 `unset` 指令；
   - 同步更新 `specs/m0-governance/testing.md`（新增 T0-8 与实测记录）。

## 测试同步摘要（详见 `specs/m0-governance/testing.md`）
- `python3 -m unittest discover -s tests -v`：**56 / 56 PASS**（`9.543s`）
- 真实 linked worktree 模拟 `GIT_DIR=$(git rev-parse --git-dir) python3 -m unittest tests/test_agent_guard.py -v`：**10 / 10 PASS**（`1.128s`），主仓库 `.git/config` SHA-256 前后完全一致
- `node --check static/app.js && node --check static/mobile.js && node --check static/core/map_viewport.js`：**PASS**
- `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m0-governance`：**PASS**

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

---

## Antigravity 修复回复区
