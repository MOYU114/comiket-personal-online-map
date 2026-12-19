# docs/reviews — Claude ↔ Antigravity 跨 Agent 协同评审目录

本目录存放各阶段在 `test/integration` 分支上的独立代码与测试评审记录（`phase-*-review.md`）。

## 协议要点（详见根目录 `AGENTS.md`）
1. **合入 `test/integration` 必带评审单（同一次推送）**：
   - 往 `test/integration` 合入任何功能或修复，**必须在同一次 `git push origin test/integration` 里带上对应的 `docs/reviews/phase-*-review.md`**（`status: READY_FOR_REVIEW`，写明 `reviewed_commit`）；
   - 没有对应评审单的改动会被视作未审核，阻止其后的合入；
   - Claude 在独立审核 worktree 中**仅修改 `docs/reviews/`** 并推送至 `origin/test/integration`；Antigravity 每次读取或更新评审文档前须先 `git pull --rebase origin test/integration`。
2. **一单对一基线（`reviewed_commit` 填分支提交，严禁改写待审单）**：
   - 一张评审单只对应它的 `reviewed_commit`；
   - **评审单的 `reviewed_commit` 必须填该功能/修复分支（从最新 `main` 切出）的最新提交，不要填 `test/integration` 上的合并提交**；如果功能依赖另一个未合入 `main` 的功能，就基于那个分支切出，并在评审单里写明依赖。这样每张单子都能独立合入 `main`，互不阻塞；
   - **审核期间如果再往 `test/integration` 合入新功能或新改动，必须另开新的评审单**，绝不可修改已提审评审单的 `reviewed_commit`（仅针对同一评审单 `CHANGES_REQUESTED` 的修复才在原单更新为 `FIXED_READY_FOR_REVERIFY`）。
3. **单文件双写状态机与写权限隔离**：
   - `READY_FOR_REVIEW`（Antigravity）：代码、Spec、`testing.md` 已同步，并与对应新评审单在**同一次推送**中推至 `origin/test/integration`；
   - `CHANGES_REQUESTED`（Claude）：提出带编号问题（`R1`、`R2`...）；
   - `FIXED_READY_FOR_REVERIFY`（Antigravity）：修复并同步更新对应 `specs/<feature>/testing.md` 后推送复审；
   - `APPROVED_TERMINATE`（**仅限 Claude**；唯一例外是 jing 在看板上 override 合入时由合入脚本写入并记 `review_override`，见 `AGENTS.md` 4.7）：审查全部通过，正文**独占一行**写入终止标记（标记文本为 `TERMINATE_REVIEW_LOOP: APPROVED` 包裹于 HTML 注释中；模板说明文字禁止写出完整标记以免误匹配）；
   - `supervisor_signoff: APPROVED`：**AG 任何情况下都严禁修改 `supervisor_signoff`**；仅在主管（jing）于看板点击「同意合入 main」后由合入流程记录。
4. **代码一致性门禁（排除 `docs/reviews/`，防绕过）**：
   - `python3 scripts/agent_guard.py check-review docs/reviews/phase-<N>-review.md --target-ref HEAD`：
     - 拒绝工作区存在未提交改动的评审单，并通过 `git show <target_ref>:<file>` 读取已提交评审单；
     - 要求终止标记**独占一行**；
     - 使用 `git diff --no-renames --name-only <reviewed_commit>..<target_ref>` 校验除 `docs/reviews/` 外无任何文件增删改或重命名。
5. **`main` 唯一合入通道、自动归档与文档门禁**：
   - **Antigravity（AG / implementer）**：**任何情况下都不推 `main`、不改 `supervisor_signoff`**；仅负责功能/修复分支开发 → 合入 `test/integration` 并同次推送带评审单 → 按 Claude 意见修复。
   - **Claude（reviewer）**：独立审核并签发 `APPROVED_TERMINATE`，结果呈报至看板。
   - **合入 `main`**：**只由主管（jing）在看板上点击「同意合入 main」后，由合入脚本精确合入该评审单审过的 `reviewed_commit`**（通过 `agent_guard.py check-merge` / CI `main-merge-gate`）。
   - **自动归档规则（`spec_partial`）**：合入 `main` 时，看板合入脚本会自动把评审单 frontmatter `specs:` 中列出的目录移入 `specs/archive/` 并更新 `specs/README.md`；纯需求/Spec 文档评审单（无实现代码）不会归档；若某功能分期开发尚未完结，必须在评审单 frontmatter 写 `spec_partial: true` 跳过本次归档。
   - **文档同步门禁（`docs_exempt`）**：看板合入脚本在合入前校验文档同步——新增 `backend/*.py` / `static/core/*.js` / `scripts/*.py` 未写入 `docs/design/architecture.md`、新增 `/api/...` 未写入 `docs/api.md`、或修改 `requirements*.txt` / `Dockerfile` / `package.json` 未写入 `docs/deployment.md` 时**拒绝合入**。若改动确实无需更新文档，在评审单 frontmatter 填写 `docs_exempt: <理由>`，由 Claude 审核把关。
   - **Antigravity 同步**：合入完成后执行 `git fetch origin` 将 `main` 最新提交同步到工作分支，再推进下一阶段。
