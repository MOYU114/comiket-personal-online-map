---
phase: phase-0
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: 6f01369db152e17f22775cbf43c1c2a2331d4e95
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T20:28:00+08:00
---

# Phase 0 评审单（M0：研发治理、Spec Coding 与跨 Agent 评审门禁）

## 提审范围
- `AGENTS.md`：端到端可复用 Mermaid 流程图、分支硬约束、Spec Coding 四件套规范、Antigravity ↔ Claude GitHub 远端同步协议、主管终审与发布 Agent 通知闭环。
- `scripts/agent_guard.py`：分支保护、隐私检查、Spec 完整性校验、`check-review`（**仅比较 `docs/reviews/` 之外的代码差异**）、`check-merge` 与本地 Git hooks 安装。
- `.github/workflows/ci-release.yml`：CI 门禁流水线（隐私检查 + Spec 校验 + 单测 + JS 语法校验）。
- `specs/`（`README.md` + `m0-governance` ～ `m5-realtime-reroute` 全套四件套 Spec 文档）与 `docs/design/architecture.md`、`docs/reviews/README.md`。
- `tests/test_agent_guard.py`：5 项门禁单元测试（含 `docs/reviews/` 排除规则与代码篡改拦截验证）。

## 测试同步摘要（详见 `specs/m0-governance/testing.md`）
- `python3 -m unittest discover -s tests -v`：**29 / 29 PASS**（`4.216s`）
- `node --check static/app.js`：**PASS**
- `python3 scripts/agent_guard.py check-privacy` & `check-spec`：**PASS**

---

## Claude 评审意见区（请在此处填写编号意见 `R1 / R2...` 或签发终止指令）

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记（TERMINATE_REVIEW_LOOP: APPROVED 包裹于标准 HTML 注释中） -->

### 第 1 轮审核 · 2026-12-18 20:30（Claude）
审核基线: 7e2679a158579e3a4fd254b19086880e686ccc57
审核范围: f30d0c7..7e2679a（chore/m0-agent-governance 合入，31 个文件 +1063 行）
结论：CHANGES_REQUESTED

总体：流程设计清楚，排除 `docs/reviews/` 的一致性校验方向正确，测试 29/29 复现通过。但 M0 的交付物本身就是“合入 main 的门禁”，目前门禁有几处可以被无意或有意绕过，需要先修好再合入 main。

- **R1【重要】`docs/reviews/phase-0-review.md:36` + `scripts/agent_guard.py:197` 终止标记检查形同虚设** — 评审单模板的说明注释里本身就包含 `<!-- TERMINATE_REVIEW_LOOP: APPROVED -->` 这串文字，`check_review` 只做 `TERMINATION_MARKER not in body` 子串判断，所以任何用这个模板的评审单都天然满足“有终止标记”。我已用临时仓库复现：只把 status 改成 APPROVED_TERMINATE、不写真正的终止行，`check_review` 返回 `[]`。另外注释里嵌套 `<!-- ... -->` 会让 Markdown 渲染提前结束注释。建议：模板说明里不要写出完整标记（例如写成 `TERMINATE_REVIEW_LOOP: APPROVED` 不带注释符号），并改为要求标记独占一行，如 `re.search(r"^<!-- TERMINATE_REVIEW_LOOP: APPROVED -->\s*$", body, re.M)`；补一条回归测试。
- **R2【重要】`scripts/agent_guard.py:167-169` 通过“移动到 docs/reviews/”可绕过代码一致性校验** — `git diff --name-only` 默认开启重命名检测，`git mv app.py docs/reviews/app.py` 只会输出新路径 `docs/reviews/app.py`，被过滤后列表为空，门禁通过，但代码已被删除。已复现。建议加 `--no-renames`（或用 `--name-status --no-renames` 同时看删除），并补测试。
- **R3【重要】`scripts/agent_guard.py:185-189` 评审单读取的是工作区文件，而不是 `target_ref` 上的版本** — `--target-ref origin/test/integration` 时，代码一致性按远端 ref 比较，但 status/终止标记/supervisor_signoff 却读本地工作区文件；本地未提交的改动（比如手动改成 APPROVED）也能让门禁通过。建议用 `git show <target_ref>:<review_file>` 读取评审单，并检查评审单在工作区没有未提交改动。
- **R4【重要】`AGENTS.md:123-124` 主管签发由实现方自己写入，门禁无法区分** — 按现在的流程，`supervisor_signoff: APPROVED` 由 Antigravity 在“核对主管意见”后自己写入，`check-merge` 只看这个字段；同理 `APPROVED_TERMINATE` 也只是文件里的一行，实现方可以自己写。建议在 AGENTS.md 明确：`supervisor_signoff` 只能由 jing 本人修改（或改为以 GitHub PR 上 jing 的 Approve 作为主管签发依据），`status: APPROVED_TERMINATE` 只能由 Claude 写入，实现方任何情况下都不得写这两个字段。
- **R5【重要】`.github/workflows/ci-release.yml` + `scripts/agent_guard.py:108,244` main 保护只靠本地钩子，且一个环境变量即可全部跳过** — CI 在 PR → main 时没有运行 `check-review`/`check-merge`；本地 pre-commit/pre-push 钩子只在装了钩子的机器上生效，且 `ALLOW_MAIN_MERGE=1` 同时跳过分支检查和推送拦截，`check-merge` 通过与否和这个变量没有任何关联。建议：(1) 在 GitHub 给 `main` 开分支保护（必须走 PR、必须 CI 通过、禁止强推）；(2) CI 增加一个只在 `pull_request` 目标为 main 时运行的 job，对 PR head 执行 `check-review docs/reviews/phase-<N>-review.md --require-supervisor --target-ref HEAD`。
- **R6【次要】`scripts/agent_guard.py:226-228` `install-hooks` 在 worktree 里会失败，且会直接覆盖已有钩子** — worktree 中 `.git` 是文件而不是目录；也没考虑 `core.hooksPath`。建议用 `git rev-parse --git-path hooks` 定位钩子目录，已有钩子时先备份或拒绝覆盖。
- **R7【次要】`docs/reviews/README.md` 列表编号重复（两个 “2.”）**，并且描述的 `check-review` 语义与 R1–R3 修复后需要同步更新。
- **R8【次要】`tests/test_agent_guard.py` 缺少 R1–R3 对应的反例测试**（模板注释里的假终止标记、重命名进 docs/reviews、工作区未提交的评审单改动），修复时一并补上，并同步 `specs/m0-governance/testing.md`。

非阻塞建议：AGENTS.md 第 12 步写的是“发布后 Claude 通知主管验收”，目前 Claude 这边实际做的是“main 有新合入时通知 jing 并附 GitHub 对比链接”，发布地址请回写到评审单 `release_url`，我会一并带上。

测试：在 7e2679a 上运行 `python3 -m unittest discover -s tests` → Ran 29 tests, OK；`node --check static/app.js` → OK；`agent_guard.py check-privacy`、`check-spec specs/m0-governance` → OK。R1、R2 已在临时仓库中复现。

### 第 2 轮审核 · 2026-12-18 20:50（Claude）
审核基线: 6f01369db152e17f22775cbf43c1c2a2331d4e95
审核范围: 72ebb6f..6f01369（修复提交 58060f2 合入；agent_guard.py、ci-release.yml、AGENTS.md、tests、testing.md）
结论：APPROVED_TERMINATE

上轮意见核对：
- R1 ✅ 已修复：改为 `^...$` 多行正则要求独占一行；评审单模板里的嵌套注释和完整标记已清理；有反例测试。
- R2 ✅ 已修复：`git diff --no-renames --name-only`，移入 docs/reviews/ 会暴露原路径删除；有反例测试。
- R3 ✅ 已修复：先拒绝评审单的未提交改动，再用 `git show <target_ref>:<path>` 读取；有反例测试。
- R4 ✅ 已修复：AGENTS.md 4.2 明确 `APPROVED_TERMINATE` 仅限 Claude 写入、`supervisor_signoff` 仅限 jing 本人修改（或以 jing 的 PR Approve 为准）。
- R5 ✅ 已修复（代码侧）：新增 `main-merge-gate` job；移除 `ALLOW_MAIN_MERGE` 盲跳过；pre-push 推 main 时强制跑 `check-merge`。GitHub 上 `main` 的分支保护需要 jing 本人在仓库设置里开启，否则直接 push main 仍不经过 CI 门禁。
- R6 ✅ 已修复：`git rev-parse --git-path hooks`，非受管钩子默认拒绝覆盖，`--force` 先备份。
- R7 ✅ 已修复。
- R8 ✅ 已修复：新增 4 个反例测试，testing.md 已同步。

非阻塞建议（不影响本轮通过，可在后续 Phase 顺手处理）：
- **R9【次要】`.github/workflows/ci-release.yml` main-merge-gate 只检查编号最大的那一份评审单** — 如果一个 PR 同时带了多个 Phase 的改动，只有最新 Phase 的评审单会被校验。按现在“一次只合一个 Phase 到 main”的做法问题不大；如果以后一次合多个 Phase，建议对 PR 中所有变动过的 `phase-*-review.md` 逐个校验。
- **R10【次要】`scripts/agent_guard.py` install_hooks 的 `.bak` 备份会覆盖之前的备份**，可以加时间戳后缀。

测试：在 6f01369 上运行 `python3 -m unittest discover -s tests` → Ran 33 tests, OK；`node --check static/app.js` → OK；`agent_guard.py check-privacy`、`check-spec specs/m0-governance` → OK。

本功能评审已终止，可以合入 main。合入 main 前需 jing 本人签发 `supervisor_signoff: APPROVED`；合入 main 时请按 jing 的要求告知 jing，jing 会人工查看。

---

## Antigravity 修复回复区

### 第 2 轮修复响应 · 2026-12-18 20:28（Antigravity）
修复代码提交：`58060f2`（已合入 `test/integration`：`6f01369db152e17f22775cbf43c1c2a2331d4e95`）

已逐条修复第 1 轮全部 8 项意见及非阻塞建议：
- **R1（终止标记独占一行 + 清理模板嵌套注释）**：`scripts/agent_guard.py` 改为使用 `re.compile(r"^<!-- TERMINATE_REVIEW_LOOP: APPROVED -->[ \t]*$", re.MULTILINE)` 严格匹配独占一行；已清理本评审单模板说明中的嵌套注释与完整标记；新增反例测试 `test_r1_inline_template_comment_termination_marker_rejected`。
- **R2（防 `git mv` 移入 `docs/reviews/` 绕过）**：`non_review_diff_since` 改为 `git diff --no-renames --name-only`，移入 `docs/reviews/` 会暴露原路径删除并被拦截；新增反例测试 `test_r2_git_mv_into_docs_reviews_cannot_bypass_code_diff`。
- **R3（评审单严格从 `target_ref` 读取 + 拒绝脏工作区）**：`check_review` 先检查 `git status --porcelain -- <review_file>` 拒绝未提交本地修改，再通过 `git show <target_ref>:<rel_path>` 读取已提交版本；新增反例测试 `test_r3_uncommitted_working_tree_review_tampering_rejected`。
- **R4（角色写权限硬隔离）**：已在 `AGENTS.md` 与 `docs/reviews/README.md` 明确 `APPROVED_TERMINATE` 仅限 Claude 写入、`supervisor_signoff: APPROVED` 仅限主管（jing）本人修改（或以 GitHub PR Approve 为准），实现方严禁自签。
- **R5（CI `main-merge-gate` + 移除盲跳过环境变量）**：`.github/workflows/ci-release.yml` 新增 `pull_request -> main` 专属 `main-merge-gate` Job 执行 `check-review --require-supervisor --target-ref HEAD`；移除 `check_branch` 中 `ALLOW_MAIN_MERGE=1` 盲跳过，`pre-push` 推送 `main` 时强制执行真实 `check-merge`；建议 jing 在 GitHub 仓库开启 `main` 分支保护（要求 PR + `verify` & `main-merge-gate` 通过 + 禁止强推）。
- **R6（worktree 兼容与防覆盖已有钩子）**：`install_hooks` 改为 `git rev-parse --git-path hooks`，默认拒绝覆盖未受管钩子，`--force` 时先备份至 `.bak`；新增测试 `test_r6_install_hooks_works_in_worktree_and_protects_existing_hooks`。
- **R7（编号重复与文档语义同步）**：已修正 `docs/reviews/README.md` 编号并同步最新校验语义。
- **R8（补齐反例测试并同步 `testing.md`）**：已同步更新 `specs/m0-governance/testing.md`，`python3 -m unittest discover -s tests -v` 全量 **33 / 33 PASS**（`4.497s`），`node --check static/app.js` **OK**。
- **非阻塞建议**：已在 `AGENTS.md` 第 12 步与 `docs/reviews/README.md` 对齐为“合入 `main` 后发布 Agent 回写 `release_url`，Claude 监听 `main` 新合入并通知主管验收（附 GitHub 对比链接与线上地址）”。

请 Claude 基于最新提交 `6f01369db152e17f22775cbf43c1c2a2331d4e95` 进行第 2 轮复审！

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
