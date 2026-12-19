---
phase: phase-owner-override
specs:
  - specs/archive/m0-governance
branch: chore/owner-override
integration_branch: test/integration
scope: governance
reviewed_commit: 16aa25ad902724bbd96594e359e0ad279fb54098
round: 1
status: READY_FOR_REVIEW
spec_partial: false
tests_synced: true
docs_exempt: ""
supervisor_signoff: PENDING
reviewer: jing
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-19T17:50:00+08:00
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
