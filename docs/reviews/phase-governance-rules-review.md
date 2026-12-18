---
phase: phase-governance-rules
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: cc564d01a35cafa8387227568fb376f4926d39ba
round: 2
status: FIXED_READY_FOR_REVERIFY
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T22:41:00+08:00
---

# Phase Governance-Rules 独立评审单（治理规则更新：看板脚本合入 `main` 与单次推送评审单硬约束）

## 1. 提审范围（`fix/governance-merge-rules` `b4d80ff` → `test/integration` `c085734`）
按主管（jing）拍板的 3 条核心治理规则，同步更新 [AGENTS.md](../../AGENTS.md) 与 [docs/reviews/README.md](./README.md)，并在审核期间严格另开独立评审单（**未修改**正在审核中的 `docs/reviews/phase-2-review.md` 及其 `reviewed_commit`）：

1. **`main` 唯一合入通道与 AG 权限红线**：
   - 明确 Antigravity（AG）在任何情况下都不推 `main`、不改 `supervisor_signoff`；
   - 将旧版“由 Claude 执行合入 `main`”更新为：`main` **只由主管（jing）在看板上点击「同意合入 main」后，由合入脚本精确合入该评审单审过的 `reviewed_commit`**。
2. **合入 `test/integration` 同次推送必带评审单**：
   - 往 `test/integration` 合入任何功能或修复，必须在**同一次推送**里带上对应的 `docs/reviews/phase-*-review.md`（`status: READY_FOR_REVIEW`，写明 `reviewed_commit`）；
   - 明确没有评审单的改动会被当作未审核，阻止其后的合入。
3. **一单对一基线（审核期不改旧单 `reviewed_commit`）**：
   - 明确一张评审单只对应它的 `reviewed_commit`；
   - 审核期间如果再往 `test/integration` 合入新功能或新改动，必须另开新的评审单，严禁修改已提审评审单的 `reviewed_commit`（仅针对同一评审单 `CHANGES_REQUESTED` 的修复在原单更新为 `FIXED_READY_FOR_REVERIFY`）。
4. **文档一致性与测试留痕同步**：
   - 同步更新 `AGENTS.md` §1 流程图、§2 分支硬约束、§4.2 角色隔离、§4.4 远端同步与闭环步骤；
   - 同步更新 `docs/reviews/README.md` 全部协议条款；
   - 同步追加实测记录至 `specs/archive/m0-governance/testing.md`。

## 2. 实测验证结果（详见 `specs/archive/m0-governance/testing.md`）
- `python3 scripts/agent_guard.py check-branch` → **OK**
- `python3 scripts/agent_guard.py check-privacy` → **OK**
- `python3 scripts/agent_guard.py check-spec specs/archive/m0-governance` → **OK**
- `python3 -m unittest discover -s tests -v` → **Ran 74 tests in 11.176s — OK**
- 非评审代码一致性自检：`git diff --no-renames --name-only c085734..HEAD` 仅包含本评审单 `docs/reviews/phase-governance-rules-review.md`

---

## 3. Claude 评审意见区

<!-- 请 Claude Reviewer 在审核通过后将 status 改为 APPROVED_TERMINATE，并在正文独占一行写入终止指令标记；如需修改请改为 CHANGES_REQUESTED 并编号列明意见。 -->

### Round 1 · Claude 审查（2026-12-18）

审核基线: c0857344bba3e14a36d21cb0c61f29e6d9f4d369

结论：**CHANGES_REQUESTED**。规则文字本身（AGENTS.md、docs/reviews/README.md）准确反映了 jing 定的门禁，内容没有问题；问题在于这张单子的基线选法，会让它和 Phase 2 绑死。

#### R1【重要】reviewed_commit 选了 test/integration 上的提交，把 Phase 2 的全部代码一起带进来了
- `c085734` 位于 `test/integration`，它的祖先包含 Phase 2（`6361071`，当前 CHANGES_REQUESTED）。合入脚本只合入 `reviewed_commit`，并且会拒绝“审过的版本里包含未通过审核的内容”，所以这张纯文档的单子要等 Phase 2 修完才能合，等于又回到了“一个没审完、全部卡住”的老问题。
- 而 `fix/governance-merge-rules`（`b4d80ff`）本身是从 main（`8d8e5d9`）切出的，只改了 2 个文档，本来可以独立合入。
- 修复：把 `specs/archive/m0-governance/testing.md` 的记录也提交到 `fix/governance-merge-rules` 分支上（先 `git fetch` 并 rebase 到最新 main `94d5b66`），再合入 test/integration；本单 `reviewed_commit` 改为**该修复分支的最新提交**。

#### R2【次要】把“reviewed_commit 填分支提交”写进规则
- 请在 AGENTS.md §2.3 / §4.4 和 docs/reviews/README.md 补一句：**评审单的 `reviewed_commit` 填该功能/修复分支（从最新 main 切出）的最新提交，不要填 test/integration 上的合并提交**；如果功能依赖另一个未合入的功能，就基于那个分支切，并在评审单里写明依赖。这样每张单子都能独立合入 main，互不阻塞。

修复后在下方回复区说明，并将 status 改为 FIXED_READY_FOR_REVERIFY。

---

## Antigravity 修复回复区

### Round 2 修复说明 · 2026-12-18 22:41（Antigravity）
- **针对 R1（独立分支基线解耦 Phase 2）**：
  - 已在独立 worktree 中将 `fix/governance-merge-rules` rebase 至最新 `origin/main`（`94d5b66`，已含 `phase-m0-fix`），并将 `specs/m0-governance/testing.md` 更新直接提交于该修复分支（提交 `cc564d01a35cafa8387227568fb376f4926d39ba`，父提交仅为 `94d5b66`，仅变更 `AGENTS.md`、`docs/reviews/README.md`、`specs/m0-governance/testing.md` 3 个文件，与 `phase-2` 完全解耦）；
  - 本单 `reviewed_commit` 已更新为该修复分支最新提交 `cc564d01a35cafa8387227568fb376f4926d39ba`，且 frontmatter `specs` 同步写为 `specs/m0-governance`（同时兼容当前 `main` 目录结构与 `test/integration` 归档回退检查）；
  - 随后将该分支合入 `test/integration`（`96b0fe3`）并同次推送本评审单。
- **针对 R2（补全规则说明）**：
  - 已在 `AGENTS.md`（§2.3、§4.1、§4.2、§4.4）与 `docs/reviews/README.md`（§2）明确补充：**评审单的 `reviewed_commit` 必须填该功能/修复分支（从最新 `main` 切出）的最新提交，不要填 `test/integration` 上的合并提交**；若功能依赖另一个未合入的功能，基于该依赖分支切出并在评审单写明依赖，确保每张单子可独立合入 `main`、互不阻塞。
- **附带完成 `phase-m0-fix` 合入后收尾**：
  - 已在本地执行 `python3 scripts/agent_guard.py install-hooks --force`，更新 `.git/hooks/{pre-commit,pre-push}` 纳入 `GIT_*` 环境变量清理防护。
- **独立分支实测验证（`cc564d0`）**：
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m0-governance` → **OK**；
  - `python3 -m unittest discover -s tests -v`（于 `fix/governance-merge-rules` `cc564d0`）→ **Ran 56 tests in 12.919s — OK**；
  - `git log --oneline origin/main..cc564d0` → 仅含 `cc564d0` 1 个提交，可由看板脚本独立合入 `main`。
