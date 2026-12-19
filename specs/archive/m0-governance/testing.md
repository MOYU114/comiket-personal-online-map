# M0 · 测试文档（与 Claude 评审同步）

## 1. 测试计划与覆盖矩阵
| 编号 | 测试项 | 验证方法 | 预期结果 |
| :--- | :--- | :--- | :--- |
| T0-1 | 分支保护 | `check_branch` 在 `main`/`master` 返回错误，在 `feat/*` 通过 | 通过 |
| T0-2 | 隐私红线 | 暂存 `.env` 或 `data/booths.csv` 时 `check_privacy` 拦截 | 通过 |
| T0-3 | Spec 完整性 | 缺失任一四件套或文件为空时 `check_spec_dir` 拦截 | 通过 |
| T0-4 | 排除 `docs/reviews/` 校验 | 在 `reviewed_commit` 后仅提交 `docs/reviews/phase-0-review.md` 时 `check_review` 通过 | 通过 |
| T0-5 | 代码篡改拦截 | 在 `reviewed_commit` 后修改任意非 `docs/reviews/` 代码文件时 `check_review` 拦截并报出文件名 | 通过 |
| T0-6 | 终止标记与主管签发 | 缺少 `<!-- TERMINATE_REVIEW_LOOP: APPROVED -->` 或 `supervisor_signoff != APPROVED` 时拦截 | 通过 |
| T0-7 | 既有全量回归 | `python3 -m unittest discover -s tests -v` + `node --check static/app.js` | 全绿 |
| T0-8 | Linked Worktree `GIT_DIR` 环境变量隔离 | 在环境变量携带 `GIT_DIR`/`GIT_WORK_TREE`/`GIT_INDEX_FILE`/`GIT_OBJECT_DIRECTORY`/`GIT_COMMON_DIR` 指向真实 worktree 时运行临时仓库测试与门禁，验证真实仓库 `.git/config`（无 `core.bare=true`/`Test Agent`）、`HEAD`、`index`、`hooks` 零改动，且 `pre-push` 钩子显式 `unset` 上述变量 | 通过 |

## 2. 实测记录
- **执行时间**：`2026-12-18 20:19 +08:00`
- **测试分支**：`chore/m0-agent-governance` → `test/integration`
- **执行命令与结果**：
  1. `python3 scripts/agent_guard.py check-branch` → `OK`
  2. `python3 scripts/agent_guard.py check-privacy` → `OK`
  3. `python3 scripts/agent_guard.py check-spec specs/m0-governance specs/m1-mobile-ui specs/m2-vector-map specs/m3-android-offline specs/m4-gps-nav specs/m5-realtime-reroute` → `OK`
  4. `python3 -m unittest discover -s tests -v` → **Ran 29 tests in 4.216s — OK**（含 5 项新增 `TestAgentGuard` 单元测试 + 24 项原有业务与安全回归测试）
  5. `node --check static/app.js` → `OK`
  6. `python3 scripts/agent_guard.py install-hooks` → 已安装本地 `.git/hooks/{pre-commit,pre-push}` 防直推 `main`/`master` 钩子。
- **第 2 轮（响应 Claude R1–R8 全部意见）· `2026-12-18 20:27 +08:00`**：
  1. `python3 scripts/agent_guard.py install-hooks --force` → 通过 `git rev-parse --git-path hooks` 安装受管钩子（含 `# managed-by: agent_guard.py` 标记与未受管钩子保护）
  2. `python3 -m unittest discover -s tests -v` → **Ran 33 tests in 4.497s — OK**（新增 4 项反例回归测试：`test_r1_inline_template_comment_termination_marker_rejected`、`test_r2_git_mv_into_docs_reviews_cannot_bypass_code_diff`、`test_r3_uncommitted_working_tree_review_tampering_rejected`、`test_r6_install_hooks_works_in_worktree_and_protects_existing_hooks`）
  3. `node --check static/app.js` → `OK`
- **第 3 轮治理缺陷修复（`fix/agent-guard-git-env` → `test/integration`）· `2026-12-18 21:55 +08:00`**：
  1. 修复 `tests/test_agent_guard.py` `_git()` 与 `scripts/agent_guard.py` `_run_git()` / `check-merge` / `pre-push` 钩子未隔离 `GIT_DIR`、`GIT_WORK_TREE`、`GIT_INDEX_FILE`、`GIT_OBJECT_DIRECTORY`、`GIT_COMMON_DIR`、`GIT_ALTERNATE_OBJECT_DIRECTORIES`、`GIT_PREFIX` 导致的 linked worktree `pre-push` 污染真实仓库缺陷；
  2. 新增回归测试 `test_git_dir_env_does_not_corrupt_real_repo`，模拟 linked worktree 钩子完整环境验证真实仓库配置与索引零篡改；
  3. `python3 -m unittest discover -s tests -v` → **Ran 56 tests in 9.792s — OK**；
  4. 在真实 linked worktree 中显式导出 `GIT_DIR=$(git rev-parse --git-dir)` 执行 `python3 -m unittest tests/test_agent_guard.py -v` → **Ran 10 tests in 1.128s — OK**，主仓库 `.git/config` SHA-256 前后完全一致；
  5. `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m0-governance` → **OK**。
- **第 4 轮治理规则更新（`fix/governance-merge-rules` 基于最新 `main` `94d5b66` → `test/integration`）· `2026-12-18 22:40 +08:00`**：
  1. 按主管（jing）最新治理拍板与 Claude Round 1 意见（R1/R2）更新 `AGENTS.md`（§1、§2、§4）与 `docs/reviews/README.md`：明确 AG 任何情况不推 `main`/不改 `supervisor_signoff`、看板点击后由脚本合入 `reviewed_commit`、合入 `test/integration` 同次推送必带评审单、审核期合新功能另开新单不改旧单，以及 **`reviewed_commit` 必须填功能/修复分支（从最新 `main` 切出）最新提交而非 `test/integration` 合并提交**；
  2. 将本轮 `testing.md` 更新直接提交于 `fix/governance-merge-rules` 分支（祖先仅为最新 `main` `94d5b66`，与 `phase-2` 完全解耦可独立合入 `main`）；
  3. 独立分支自检：`python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m0-governance` → **OK**；`python3 -m unittest discover -s tests -v` → 全绿。

### 2026-12-18 · `fix/redact-deploy-url`（基于 `main` `3334b68`）
- 隐去仓库中的 Cloud Run 线上地址、服务名与 GCP 项目编号（评审单、`specs/README.md`、M6 `testing.md`、`tests/test_m6_batch2.py` 改为占位符/假编号 `123456789012`）。
- `agent_guard.py check-privacy` 新增文件内容扫描：已跟踪/暂存文件中出现 Cloud Run 默认域名（`*-<项目编号>.<region>.run.app` 与旧版 `*.a.run.app`）即报错。
- 新增回归用例 `test_check_privacy_blocks_cloud_run_url_in_content`。
- `python3 -m unittest discover -s tests` → **90 / 90 OK**；`check-privacy` → **OK**。

### 2026-12-19 · `chore/worktree-location`
- `AGENTS.md` 第 2 节新增第 5 条：worktree 统一建在 `~/comiket-worktrees/`，主管合入 main 后由本机清理脚本自动删除已合入且干净的 worktree。纯文档改动。
- `python3 scripts/agent_guard.py check-privacy` → OK。

### 2026-12-19 · `chore/archive-and-docs`（Round 1，基于 `main` `fd11e0b`）
- 将 12 个已合入 `main` 的 Spec 目录（`m3-android-offline`、`m4-gps-nav`、`m5-realtime-reroute`、`m8-official-booth-cells`、`m9-route-style-playback`、`docs-readme-user-guide`、`fix-search-autofill`、`m10-ai-research-skill-import`、`m11-export-map-pdf`、`m12-catalog-cell-highlight`、`fix-ci-android-sdk`、`fix-x-parse-booth`）纯移动至 `specs/archive/`，保留 7 个未合入活跃 Spec（`m13`–`m19`）在 `specs/`，并同步更新 `specs/README.md` 双表索引。
- `python3 scripts/agent_guard.py check-branch && check-privacy` → **OK**；`check-spec` 对 12 组新旧路径 + 7 个活跃 Spec + `specs/m0-governance` 全部 **OK**。
- `python3 -m unittest discover -s tests -v` → **Ran 112 tests in 23.039s — OK**。

### 2026-12-19 · `chore/archive-and-docs`（Round 2 响应 Claude R1/R2，基于最新 `main` `5b55935`）
- Rebase 至最新 `origin/main`（`5b55935`，保留自动归档的 `specs/archive/m14-circle-csv-import/`、12 份历史已合入 Spec 归档及 6 份活跃 Spec `m13`/`m15`–`m19`，`specs/README.md` 双表结构对齐）。
- **R1 文档补齐**：
  - `docs/api.md`：补充 `GET /api/export/pdf`、`GET /api/skills/comiket-x-research` 及 `POST /api/x/parse` 的 `422`（`X_NOT_VISIBLE`）/ `504`（`X_NETWORK`）错误码说明；
  - `docs/roadmap.md`：标注 M10、M11、M12、M14 已上线并将计划中列表补齐至 M19；
  - `docs/design/architecture.md`：补充 `backend/cell_geometry.py`（含 `static/core/cell_geometry.js`）、`backend/pdf_exporter.py`、`static/core/x_parser.js`，并完整保留 M14 模块说明；
  - `docs/deployment.md`：补充 `requirements-cloud.txt` 中的 `pymupdf>=1.24.0` 依赖与 AGPL-3.0 许可说明；
  - `README.md`：更新中文使用指南，覆盖「📄 导出路线图 PDF」、Web Catalog 半格涂色、「➕ 添加摊位」与粘贴识别、「📤 导入 CSV」（多文件/文件夹、AI 调研 Skill 产出、Comiket Web カタログ 收藏清单）。
- **R2 规则落盘**：在 `AGENTS.md` 与 `docs/reviews/README.md` 写入看板合入自动归档规则（纯需求单不归档、分期未完功能写 `spec_partial: true`）及文档同步门禁规则（新增后端/前端核心/脚本、`/api/...` 或依赖变更需同步文档，确无需更新时写 `docs_exempt: <理由>` 交由 Claude 审核）。
- 隐私与泄露自查：`git diff origin/main` 零线上 `*.run.app` URL、零服务名/GCP 项目编号/个人隐私信息。
- `python3 -m unittest discover -s tests -v` → **Ran 117 tests in 39.437s — OK**。
- `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m0-governance` → **OK**（含 6 份活跃 Spec 与 `m14` 归档回退校验全绿）。

### 2026-12-19 · `chore/owner-override`（jing 自审 override 合入规则）
- `AGENTS.md` 新增 4.7「主管 override」，第 2 节红线补一句例外；`docs/reviews/README.md` 注明 `APPROVED_TERMINATE` 的 override 例外。
- 看板侧（本机 `~/comiket-dashboard`，不在仓库内）：`merge_main.py --override`、看板按钮与确认框。用本地假远端对 `phase-m23` 试合：普通合入被拒（未审核）；override 合入时范围门禁照常拦下越界文件；跳过范围/文档门禁后能完成合入，评审单写入 `review_override`、override 小节与终止标记，签字提交与合并提交标题均注明 override。
- 纯文档改动，无代码与测试变更。
