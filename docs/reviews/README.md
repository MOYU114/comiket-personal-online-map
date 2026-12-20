# docs/reviews — 开发方 ↔ 审核方 跨 Agent 协同评审目录

本目录存放各阶段在 `test/integration` 分支上的独立代码与测试评审记录（`phase-*-review.md`）。

## 协议要点（详见根目录 `AGENTS.md`）
1. **合入 `test/integration` 必带评审单（同一次推送）**：
   - 往 `test/integration` 合入任何功能或修复，**必须在同一次 `git push origin test/integration` 里带上对应的 `docs/reviews/phase-*-review.md`**（`status: READY_FOR_REVIEW`，写明 `reviewed_commit`）；
   - 没有对应评审单的改动会被视作未审核，阻止其后的合入；
   - 审核方在独立审核 worktree 中**仅修改 `docs/reviews/`** 并推送至 `origin/test/integration`；Antigravity 每次读取或更新评审文档前须先 `git pull --rebase origin test/integration`。
2. **一单对一基线（`reviewed_commit` 填分支提交，严禁改写待审单）**：
   - 一张评审单只对应它的 `reviewed_commit`；
   - **评审单的 `reviewed_commit` 必须填该功能/修复分支（从最新 `main` 切出）的最新提交，不要填 `test/integration` 上的合并提交**；如果功能依赖另一个未合入 `main` 的功能，就基于那个分支切出，并在评审单里写明依赖。这样每张单子都能独立合入 `main`，互不阻塞；
   - **审核期间如果再往 `test/integration` 合入新功能或新改动，必须另开新的评审单**，绝不可修改已提审评审单的 `reviewed_commit`（仅针对同一评审单 `CHANGES_REQUESTED` 的修复才在原单更新为 `FIXED_READY_FOR_REVERIFY`）。
3. **单文件双写状态机与写权限隔离**：
   - `READY_FOR_REVIEW`（Antigravity）：代码、Spec、`testing.md` 已同步，并与对应新评审单在**同一次推送**中推至 `origin/test/integration`；
   - `CHANGES_REQUESTED`（审核方）：提出带编号问题（`R1`、`R2`...）；
   - `FIXED_READY_FOR_REVERIFY`（Antigravity）：修复并同步更新对应 `specs/<feature>/testing.md` 后推送复审；
   - `APPROVED_TERMINATE`（**仅限审核方**；唯一例外是 jing 在看板上 override 合入时由合入脚本写入并记 `review_override`，见 `AGENTS.md` 4.7）：审查全部通过，正文**独占一行**写入终止标记（标记文本为 `TERMINATE_REVIEW_LOOP: APPROVED` 包裹于 HTML 注释中；模板说明文字禁止写出完整标记以免误匹配）；
   - `supervisor_signoff: APPROVED`：**AG 任何情况下都严禁修改 `supervisor_signoff`**；仅在主管（jing）于看板点击「同意合入 main」后由合入流程记录。
4. **代码一致性门禁（排除 `docs/reviews/`，防绕过）**：
   - `python3 scripts/agent_guard.py check-review docs/reviews/phase-<N>-review.md --target-ref HEAD`：
     - 拒绝工作区存在未提交改动的评审单，并通过 `git show <target_ref>:<file>` 读取已提交评审单；
     - 要求终止标记**独占一行**；
     - 使用 `git diff --no-renames --name-only <reviewed_commit>..<target_ref>` 校验除 `docs/reviews/` 外无任何文件增删改或重命名。
5. **`main` 唯一合入通道、自动归档与文档门禁**：
   - **Antigravity（AG / implementer）**：**任何情况下都不推 `main`、不改 `supervisor_signoff`**；仅负责功能/修复分支开发 → 合入 `test/integration` 并同次推送带评审单 → 按审核方意见修复。
   - **审核方（reviewer，任意模型，见下文「切换审核模型」）**：独立审核并签发 `APPROVED_TERMINATE`，结果呈报至看板。
   - **合入 `main`**：**只由主管（jing）在看板上点击「同意合入 main」后，由合入脚本精确合入该评审单审过的 `reviewed_commit`**（通过 `agent_guard.py check-merge` / CI `main-merge-gate`）。
   - **自动归档规则（`spec_partial`）**：合入 `main` 时，看板合入脚本会自动把评审单 frontmatter `specs:` 中列出的目录移入 `specs/archive/` 并更新 `specs/README.md`；纯需求/Spec 文档评审单（无实现代码）不会归档；若某功能分期开发尚未完结，必须在评审单 frontmatter 写 `spec_partial: true` 跳过本次归档。
   - **文档同步门禁（`docs_exempt`）**：看板合入脚本在合入前校验文档同步——新增 `backend/*.py` / `static/core/*.js` / `scripts/*.py` 未写入 `docs/design/architecture.md`、新增 `/api/...` 未写入 `docs/api.md`、或修改 `requirements*.txt` / `Dockerfile` / `package.json` 未写入 `docs/deployment.md` 时**拒绝合入**。若改动确实无需更新文档，在评审单 frontmatter 填写 `docs_exempt: <理由>`，由审核方把关。
   - **Antigravity 同步**：合入完成后执行 `git fetch origin` 将 `main` 最新提交同步到工作分支，再推进下一阶段。

## 切换审核模型（jing 2026-12-20 定）

审核方不写死是 Claude。Claude 额度用完时，可以换 Codex、Gemini、Astra 或任何其他模型来审，流程和门禁完全一样。

- **谁在审，看评审单的 `reviewer:`**。填模型名即可，如 `reviewer: claude`、`reviewer: codex`、`reviewer: gemini`、`reviewer: astra`，不限取值。开发方提审时填预定的审核方；接手审核的模型在写 `CHANGES_REQUESTED` 或 `APPROVED_TERMINATE` 时把它改成自己的名字。
- **门禁只认状态，不认是谁**。`check-review`、CI `main-merge-gate` 和看板合入脚本只看 `status: APPROVED_TERMINATE` 加独占一行的终止标记，任何模型写的都有效。看板上的「等 X 审核」「未经 X 审核」也读 `reviewer:` 显示，不写死 Claude。
- **审核方尽量不要和开发方是同一个模型**。`reviewer` 与 `implementer` 相同时，`check-submit` 会提醒（不拦提审）。
- **换人怎么做**：
  1. 在新模型的对话里把下面这段话发给它（把 `<模型名>` 和单号换掉）：
     > 你是 comiket-planner 的审核方（reviewer），名字记为 `<模型名>`。先读 `AGENTS.md` 第 4 节和 `docs/reviews/README.md`，文中写的“Claude”都指审核方，也就是你。在 `~/comiket-worktrees/review` 这个审核 worktree 里 `git fetch origin`，读 `origin/test/integration` 上的 `docs/reviews/phase-<id>-review.md`，对照 `reviewed_commit` 的代码、Spec 和 `testing.md` 审查（测试以 CI 结果为准，不在本地跑全量）。只改 `docs/reviews/`：把 `reviewer:` 改成 `<模型名>`，有问题写 `status: CHANGES_REQUESTED` 和编号意见 R1、R2…；全部通过写 `status: APPROVED_TERMINATE`，并在正文单独一行写终止标记。提交后推到 `origin/test/integration`。不改代码，不推 `main`，不改 `supervisor_signoff`。
  2. 复审回到同一个模型的同一个会话（一单一会话，见 `AGENTS.md` 4.5 第 9 条）。中途换模型也可以，新模型接着写下一轮，`round` 照常加一。
  3. Claude 那边原来的定时审核任务只会让 Claude 去审；换成别的模型后，提审时在它的对话里说一句“某某提审了”即可。

## 合入走 GitHub PR（jing 2026-12-20 定）

jing 的“同意合入”改在 GitHub 上做：看板不再直接推 `main`，而是开一个 PR，jing 在 GitHub 上看改动、看 CI，然后点合并。

1. **审核通过后开 PR**。审核方写完 `APPROVED_TERMINATE` 并推到 `test/integration` 后，在本机运行：
   ```bash
   python3 ~/comiket-dashboard/merge_main.py docs/reviews/phase-<id>-review.md
   ```
   也可以由 jing 在看板上点「📤 开 PR 到 main」，效果一样。脚本照旧做全部检查：前置未审单、与最新 `main` 的冲突、防夹带、范围和文档门禁、全量测试、隐私扫描。通过后把合并结果推到 `merge/<phase>` 分支，并开一个到 `main` 的 PR；已有 PR 就更新。`main` 不会动。
2. **PR 里有什么**：最新 `main` + 审过的 `reviewed_commit` + 签好字的评审单 + 自动归档的 Spec。PR 描述里有评审单链接、审核方、合入说明、包含的提交和检查结果。
3. **签字**：脚本把 `supervisor_signoff: APPROVED` 随 PR 一起写进评审单，并注明“jing 合并此 PR 即为终审签字”。PR 没合并，这份签字就不会进 `main`。
4. **CI 门禁**：PR 上的 `main-merge-gate` 运行 `agent_guard.py check-pr`，检查审核方的 `APPROVED_TERMINATE`、终止标记、签字，并且 PR 改到的非评审文件都必须是审过版本改过的文件（Spec 归档移动除外）。
5. **不要直接从特性分支开 PR 到 `main`**。只用上面的脚本（或看板按钮）开 `merge/<phase>` PR：签字、Spec 归档和防夹带检查都在它里面。M35 就是先合了特性分支的 PR，Spec 没有归档，事后补的。
6. **jing 合并**：合并方式选 **Create a merge commit**，不要 squash 或 rebase，看板靠提交关系判断是否已合入。不想合就关掉 PR。
7. **合并之后**：看板会显示 PR 已合并。删除已合入的分支、清理 worktree、触发部署，现在需要手动运行：`python3 ~/comiket-dashboard/merge_main.py --after-pr docs/reviews/phase-<id>-review.md`。
8. **强制合入**：看板上的「⚠ 强制开 PR（jing）」同样只是开 PR，PR 标题带“⚠ 强制”，评审单记下 override；jing 在 GitHub 合并后才生效。
