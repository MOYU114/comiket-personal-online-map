---
phase: phase-worktree-location
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: 39cbd4ca668c168f2b4c14d0ed54ae887db5031c
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:19:29+08:00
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

### Round 1 · Claude 审查（2026-12-19）

审核基线: 39cbd4ca668c168f2b4c14d0ed54ae887db5031c

结论：**APPROVED_TERMINATE**。

- 纯文档：AGENTS.md 新增“worktree 统一放 `~/comiket-worktrees/`、合入后自动清理已进 main 且无未提交改动的 worktree”，并明确 `review`、`integ-merge` 两个共享 worktree 和 detached HEAD 不会被删。规则清楚，和看板清理脚本的行为一致。
- 本分支 GitHub CI 失败是因为它基于 M11 合入后的 main（PDF 库问题），与本单无关；`fix/ci-pymupdf` 合入后即恢复。本机 108 个测试 OK。
- 非阻塞：后台看板服务受 macOS 隐私限制访问不了“文稿”文件夹，自动清理暂时不能生效（另行处理）。

#### 合入说明（给 jing）
- **改了什么**：在协作规则里写明所有 AI 新建的工作目录统一放到 `~/comiket-worktrees/`，你在看板点合入后会自动清理已经合进 main 的那些。
- **为什么**：之前各种工作目录散落在“文稿”里，越积越多。
- **影响范围**：只改规则文档，**不需要重新部署**。
- **风险**：无。
- **测试**：纯文档。
- **合入后要做的**：如果希望自动清理真正生效，需要按协调那边给的办法给 python3 开“完全磁盘访问权限”，或手动跑清理脚本。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 01:19（看板按钮）
jing 于 2026-12-19 01:19 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
