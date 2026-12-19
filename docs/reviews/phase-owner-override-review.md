---
phase: phase-owner-override
specs:
  - specs/archive/m0-governance
branch: chore/owner-override
integration_branch: test/integration
scope: governance
reviewed_commit: 16aa25ad902724bbd96594e359e0ad279fb54098
round: 1
status: APPROVED_TERMINATE
spec_partial: false
tests_synced: true
docs_exempt: ""
supervisor_signoff: APPROVED
reviewer: jing
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-19T17:46:40+08:00
review_override: "jing 2026-12-19T17:46:40+08:00 (owner override, no Claude approval; status was READY_FOR_REVIEW)"
---

# Phase Owner-Override 评审单（jing 自审 override 合入规则，纯文档）

## 背景
jing（2026-12-19）：小需求由 jing 自己审核即可，看板上要有 override 权限，不必等 Claude 审核。

## 提审范围（分支 `chore/owner-override` `16aa25a`，基于 `main` `ba9b23d`）
1. `AGENTS.md`：第 2 节红线补一句 override 例外；新增 4.7「主管 override」（入口、适用状态、保留的门禁、留痕字段、只有 jing 能用）。
2. `docs/reviews/README.md`：`APPROVED_TERMINATE` 仅限 Claude 的说明补上 override 例外。
3. `specs/archive/m0-governance/testing.md` 追加记录。

看板代码（`~/comiket-dashboard` 的 `merge_main.py --override`、`server.py`、`build_dashboard.py`）在本机，不在本仓库，已上线。

## 审核
本单由 jing 审核（Claude 编写，不自审）。可以直接用看板上的新按钮 override 合入。

### 主管 override 合入 · 2026-12-19 17:46（看板按钮）
jing 于 2026-12-19 17:46 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `READY_FOR_REVIEW`（第 1 轮），由 jing 本人审核后合入 `reviewed_commit` 16aa25a。上面的状态与终止标记由合并脚本按 jing 的 override 写入，其余门禁（只合审过版本、防夹带、范围/文档门禁、隐私与全量测试）照常执行。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
