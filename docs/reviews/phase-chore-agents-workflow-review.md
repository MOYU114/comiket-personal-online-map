---
phase: phase-chore-agents-workflow
specs: []
branch: chore/agents-workflow
integration_branch: test/integration
scope: governance
reviewed_commit: f6755ec5f424d12dcf03b7a0eb668b464ea03817
round: 1
status: APPROVED_TERMINATE
spec_partial: false
docs_exempt: 纯文档改动，仅更新 AGENTS.md 流程规范
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: claude
release_revision: ""
release_url: ""
updated_at: 2026-12-19T15:58:08+08:00
---

# 评审单：AGENTS.md 写入多 coder 分工与提审规范

审核基线: f6755ec5f424d12dcf03b7a0eb668b464ea03817

**结论：APPROVED**（纯文档，Claude 按 jing 当天确认的规范撰写；无代码改动，check-privacy 通过）

#### 合入说明（给 jing）
- **改了什么**：AGENTS.md 新增 4.5 节，写入今天定下的 9 条规范：按 venue / editor / offline / import 分工并以 scopes.json 为准、越界写 scope_exempt、公共文件每个不超过 120 行、各范围独立 css；整单做完再提审一次；计划书不单独审和合；reviewed_commit 填特性分支提交；后合入的一方 rebase；worktree 统一放 ~/comiket-worktrees/；合入后关闭对应窗口；场馆数据以官方场馆图为准；审核按 spec 分会话。
- **为什么**：jing 要求把这些规范整理进仓库，让每个 Astra 窗口开工就能看到。
- **影响范围**：只有 AGENTS.md，不影响应用功能和部署内容。
- **风险**：无。
- **测试**：check-branch、check-privacy 通过。
- **合入后要做的**：各 coder 窗口下次开工前 `git fetch` 读一遍 AGENTS.md 4.5。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 15:58（看板按钮）
jing 于 2026-12-19 15:58 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
