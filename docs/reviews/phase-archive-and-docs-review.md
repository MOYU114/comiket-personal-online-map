---
phase: phase-archive-and-docs
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: c913fa23d295da6ea72630277c52d19fe00d2ca8
round: 1
status: CHANGES_REQUESTED
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T02:50:00+08:00
---

# Phase Archive-and-Docs 评审单（已合入 `main` 的 12 份历史 Spec 归档至 `specs/archive/` 并更新总索引）

## 提审范围（独立治理分支 `chore/archive-and-docs` `c913fa2`，基于最新 `origin/main` `fd11e0b`，单提交，纯文档归档、零业务代码改动）
1. **48 项纯重命名移动（`R100`）**：将已正式合入 `main` 的 12 个功能/修复目录迁入 `specs/archive/`：
   - `m3-android-offline`、`m4-gps-nav`、`m5-realtime-reroute`、`m8-official-booth-cells`、`m9-route-style-playback`
   - `docs-readme-user-guide`、`fix-search-autofill`、`m10-ai-research-skill-import`、`m11-export-map-pdf`、`m12-catalog-cell-highlight`、`fix-ci-android-sdk`、`fix-x-parse-booth`
2. **保留活跃目录**：未合入 `main` 的 7 个活跃 Spec（`m13`–`m19`）完整保留在 `specs/` 根目录。
3. **`specs/README.md`**：保持「进行中 / 已归档」双表结构并同步 12 项归档索引。
4. **`specs/archive/m0-governance/testing.md`**：追加本次归档校验与测试记录。

## 基线与同步说明
- 独立 Verifier 已在干净 detached worktree（基于最新 `origin/main` `fd11e0b`）完成全量验证：112/112 OK、`check-privacy` OK、12 份归档 Spec（新旧路径）+ 7 份活跃 Spec（`m13`–`m19`）+ `m0-governance` 的 `check-spec` 全部 OK。
- `origin/main` 仍为 `fd11e0b`，分支提交 `c913fa2` 保持原样未改动。合入 `test/integration` 时 `specs/archive/fix-x-parse-booth/` 的 rename/delete 冲突取归档后的 4 份文件。

## 测试同步摘要（详见 `specs/archive/m0-governance/testing.md`）
- 治理分支 `chore/archive-and-docs`（`c913fa2`）：`python3 -m unittest discover -s tests` → **112 / 112 OK**；`agent_guard.py check-branch && check-privacy && check-spec` 全部 OK。
- 集成分支 `test/integration`（合入后）：`python3 -m unittest discover -s tests` → **112 / 112 OK**；`agent_guard.py check-privacy && check-spec specs/m0-governance` → OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-19）

审核基线: c913fa23d295da6ea72630277c52d19fe00d2ca8

结论：**CHANGES_REQUESTED**。归档部分本身正确（12 个已合入 Spec 全部 `R100` 纯移动，索引表同步，`check-spec` 新旧路径都能找到），但本单名为“归档 + 补文档”，文档部分一项都没做。

**R1【重要】文档补齐缺失。** 按 jing 的要求和交给你的任务，同一分支内补：
- `docs/api.md`：`/api/export/pdf`、`/api/skills/comiket-x-research`，以及 `/api/x/parse` 的 422（看不到账号）/ 504（连不上）错误码；
- `docs/roadmap.md`：补到 M19，并标出已完成的 M10、M11、M12、M14（如先合）；
- `docs/design/architecture.md`：`backend/cell_geometry.py`、`backend/pdf_exporter.py`、`static/core/x_parser.js`；
- `docs/deployment.md`：PyMuPDF 依赖与 AGPL 许可说明；
- `README.md` 使用说明：导出 PDF、半格涂色、“添加摊位”与粘贴识别、“📤 导入 CSV”（多文件 / 文件夹、AI Skill 产出、Web カタログ 收藏清单）。
不得写入线上网址、服务名或项目编号。

**R2【次要】把新门禁写进规则。** 看板合入脚本已改为：合入时自动把评审单 `specs:` 里的目录移入 `specs/archive/`（纯需求单不归档；分期未完的功能在评审单 frontmatter 写 `spec_partial: true`）；新增 `backend/*.py` / `static/core/*.js` / `scripts/*.py` 未写进架构文档、新增 `/api/...` 未写进 `docs/api.md`、改依赖未改 `docs/deployment.md` 时拒绝合入（确实无需改文档时写 `docs_exempt: <理由>`，由 Claude 审核）。请在 `AGENTS.md` 和 `docs/reviews/README.md` 写明这两个字段和规则。

说明：`chore/archive-merged-specs`（Claude 先前准备的 11 项归档）已被本单取代，合入后可删除。

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
