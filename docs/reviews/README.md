# docs/reviews — Claude ↔ Antigravity 跨 Agent 协同评审目录

本目录存放各阶段在 `test/integration` 分支上的独立代码与测试评审记录（`phase-<N>-review.md`）。

## 协议要点（详见根目录 `AGENTS.md`）
1. **GitHub 远端同步（独立 Worktree）**：
   - Claude 在独立审核 worktree 中**仅修改 `docs/reviews/`** 并 `git push origin test/integration`；
   - Antigravity 提审前先推送代码到 `origin/test/integration`，每次修改评审文档前先 `git pull --rebase origin test/integration`。
2. **单文件双写状态机与写权限隔离**：
   - `READY_FOR_REVIEW`（Antigravity）：代码、Spec、`testing.md` 已同步并推至 `test/integration`；
   - `CHANGES_REQUESTED`（Claude）：提出带编号问题（`R1`、`R2`...）；
   - `FIXED_READY_FOR_REVERIFY`（Antigravity）：修复并同步更新对应 `specs/<feature>/testing.md` 后推送复审；
   - `APPROVED_TERMINATE`（**仅限 Claude**）：审查全部通过，正文**独占一行**写入终止标记（标记文本为 `TERMINATE_REVIEW_LOOP: APPROVED` 包裹于 HTML 注释中；模板说明文字禁止写出完整标记以免误匹配）；
   - `supervisor_signoff: APPROVED`：仅在主管（jing）同意后由主管或经 jing 授权合入 `main` 的 Claude（reviewer）记录；实现方（Antigravity）严禁修改 `supervisor_signoff`。
3. **代码一致性门禁（排除 `docs/reviews/`，防绕过）**：
   - `python3 scripts/agent_guard.py check-review docs/reviews/phase-<N>-review.md --target-ref HEAD`：
     - 拒绝工作区存在未提交改动的评审单，并通过 `git show <target_ref>:<file>` 读取已提交评审单；
     - 要求终止标记**独占一行**；
     - 使用 `git diff --no-renames --name-only <reviewed_commit>..<target_ref>` 校验除 `docs/reviews/` 外无任何文件增删改或重命名。
4. **主管终审、谁合入 `main` 与后续同步**：
   - **Antigravity（implementer）**：只负责功能分支开发 → 合入 `test/integration` → 测试全绿后提审（`READY_FOR_REVIEW`）→ 按意见修复（`FIXED_READY_FOR_REVERIFY`），**不执行 `test/integration → main` 的合并，也不修改 `supervisor_signoff`**；
   - **Claude（reviewer）**：签发 `APPROVED_TERMINATE` 并经主管（jing）同意后，**由 Claude 负责将 `test/integration` 合入 `main`**，并通过 jing 通知 Antigravity（附 GitHub 对比链接）；
   - **Antigravity 同步**：收到合入通知后执行 `git fetch origin` 将 `main` 最新提交同步到工作分支，再推进下一阶段（并按需触发线上部署）。
