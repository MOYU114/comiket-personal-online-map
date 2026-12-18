---
phase: phase-governance-rules
specs:
  - specs/archive/m0-governance
branch: test/integration
reviewed_commit: c0857344bba3e14a36d21cb0c61f29e6d9f4d369
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T22:32:00+08:00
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
