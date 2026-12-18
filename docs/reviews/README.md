# docs/reviews — Claude ↔ Antigravity 跨 Agent 协同评审目录

本目录存放各阶段在 `test/integration` 分支上的独立代码与测试评审记录（`phase-<N>-review.md`）。

## 协议要点（详见根目录 `AGENTS.md`）
1. **GitHub 远端同步（独立 Worktree）**：
   - Claude 在独立审核 worktree 中**仅修改 `docs/reviews/`** 并 `git push origin test/integration`；
   - Antigravity 提审前先推送代码到 `origin/test/integration`，每次修改评审文档前先 `git pull --rebase origin test/integration`。
2. **单文件双写状态机**：
   - `READY_FOR_REVIEW`：Antigravity 提审，附带 `reviewed_commit` 与 `tests_synced: true`；
   - `CHANGES_REQUESTED`：Claude 提出带编号问题（`R1`、`R2`...）；
   - `FIXED_READY_FOR_REVERIFY`：Antigravity 修复并同步更新对应 `specs/<feature>/testing.md` 后推送复审；
   - `APPROVED_TERMINATE`：Claude 审查全部通过，正文写入 `<!-- TERMINATE_REVIEW_LOOP: APPROVED -->`。
2. **代码一致性门禁（排除 `docs/reviews/`）**：
   - `python3 scripts/agent_guard.py check-review docs/reviews/phase-<N>-review.md` 校验 `reviewed_commit` 是当前 `HEAD` 祖先，且 `reviewed_commit..HEAD` 之间**除 `docs/reviews/` 外无任何文件变更**。
3. **主管终审与自动发布**：
   - Claude 签发 `APPROVED_TERMINATE` 后，先核对主管意见并置 `supervisor_signoff: APPROVED`，门禁通过后合并 `main`，自动触发发布 Agent 线上部署，再由 Claude 通知主管验收。
