---
phase: phase-worktree-location
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: 39cbd4ca668c168f2b4c14d0ed54ae887db5031c
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:20:00+08:00
---

# Phase Worktree-Location 评审单（worktree 统一存放 + 合入后自动清理，纯文档）

## 背景
jing 反馈各 Agent 建的 worktree 散落在 `~/Documents` 下且合入后没人清理。

## 提审范围（分支 `chore/worktree-location` `39cbd4c`，基于 `main` `177183b`）
1. `AGENTS.md` 第 2 节新增第 5 条：任何 Agent 新建 worktree 只能放在 `~/comiket-worktrees/<分支名把 / 换成 ->`；合入 main 后由本机清理脚本自动删除已合入且无未提交改动的 worktree 与本地分支；`review`、`integ-merge` 共享工具 worktree 与 detached HEAD 不删。
2. `specs/archive/m0-governance/testing.md` 追加记录。

> 仓库外配套（不在本单代码范围）：看板目录新增 `cleanup_worktrees.py`，`merge_main.py` 合入推送后尽力调用；定时任务 `comiket-main-merge-notify` 检测到 main 更新时也会调用（后者有「文稿」目录访问权限，兜底）。

## 测试同步摘要
- 纯文档；`check-privacy` OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->
