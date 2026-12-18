---
phase: phase-m0-fix
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: 335b12f90796f277fa2c626df855f7b444a1b831
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T22:31:46+08:00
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

### 第 1 轮审核 · 2026-12-18 22:20（Claude）
审核基线: 335b12f90796f277fa2c626df855f7b444a1b831
审核范围: 8d8e5d9..335b12f（`scripts/agent_guard.py`、`tests/test_agent_guard.py`、`specs/m0-governance/testing.md`）
结论：APPROVED_TERMINATE

核对：
- `_run_git()`、check-merge 拉起的 unittest 子进程、测试里的 `_git()` 都去掉了 GIT_DIR 等 7 个变量；生成的 pre-push 钩子在调用前也 `unset` 了这些变量。其余测试里的 subprocess 只调用 node，不涉及 git。
- 复现对比：我在临时目录克隆仓库并建 linked worktree，用钩子同款环境（`GIT_DIR=<worktree gitdir>`，再加 `GIT_WORK_TREE`）跑全量测试。
  - 修复前（8d8e5d9）：8 个 error，真实仓库 `.git/config` 被改写（与 21:44 的事故一致）。
  - 修复后（335b12f）：56 个测试全部 OK，`.git/config` 前后哈希一致，worktree 无改动。
- 新增回归测试 `test_git_dir_env_does_not_corrupt_real_repo` 覆盖了 config、HEAD、index、hooks 都不被改动，断言到位。

非阻塞建议：
- 已经装在 `.git/hooks/pre-push` 里的是旧钩子，不含 `unset`。合入后请运行一次 `python3 scripts/agent_guard.py install-hooks --force`，否则旧钩子里仍然没有那道防线。不过 check-merge 本身已经清理了环境变量，不重装也不会再出事故。
- 测试里重复定义了 `GIT_ENV_VARS_TO_STRIP` 和 `_clean_git_env`，可以直接复用 `agent_guard` 里的版本，避免两处不同步。

测试：在 335b12f 上运行 `python3 -m unittest discover -s tests` → Ran 56 tests, OK。

#### 合入说明（给 jing）
- **改了什么**：
  - 修了治理测试的一个 bug：在独立工作目录里推送 main 时，测试会把真实仓库的配置改坏（今晚 21:44 出过一次，已手工恢复）。
  - 推送检查脚本和测试在调用 git 之前，都会清掉 git 传给钩子的环境变量。
  - 新增一个回归测试，专门验证这种情况下真实仓库一个字节都不会被改动。
  - 顺带记录了 M6 的线上地址和版本（cmk-4cac2839-00010-gpj）。
- **为什么**：不修的话，以后每次在独立目录推送 main，都会把你和 Gemini 的主目录弄坏。
- **影响范围**：只改了 `scripts/agent_guard.py`、`tests/test_agent_guard.py` 和两份文档。不涉及网站功能，不需要重新部署。
- **风险**：低。已经装在本地的旧检查钩子需要重装一次，才能拿到新的防护；不重装也不会再出事，因为检查脚本本身已经修好了。
- **测试**：
  - 56 个测试全绿。
  - 按事故时的场景复现对比：修复前配置被改坏，修复后配置的哈希前后一致。
- **合入后要做的**：让 AG 运行一次 `python3 scripts/agent_guard.py install-hooks --force`。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

### 主管终审 · 2026-12-18 22:31（看板按钮）
jing 于 2026-12-18 22:31 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
