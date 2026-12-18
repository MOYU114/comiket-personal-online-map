---
phase: phase-m16
specs:
  - specs/m16-heat-weight-settings
branch: test/integration
reviewed_commit: 073085ba1464e39e8d9dec2e6d690b949076e3ea
round: 1
status: CHANGES_REQUESTED
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T03:05:00+08:00
---

# Phase M16 评审单（热度档位、缺失值补全与用户规划权重设置）

## 提审范围（独立功能分支 `feat/m16-heat-weight-settings` `073085b`，基于最新 `origin/main` `fd11e0b`，17 文件 +1899/-101）
1. **`backend/router.py` / `static/core/router.js`**：参数化 `DEFAULT_PLANNER_WEIGHTS`、`validate_planner_weights` / `validatePlannerWeights`；缺失值补全策略 `missing_strategy`（默认 `mean`，可选 `median` / 旧版 `ignore`），同日不足 3 条回退全日程再回退 50 分，理由带 `(估算)` 标记；支持 `popularity_preset`（`cold`/`normal`/`hot`/`very_hot` → 20/45/70/90）与 `heat_override`（0–100，手动分优先，保留 `auto_heat_score`）。
2. **`backend/db.py` / `backend/server.py` / `backend/exporter.py` / `backend/pdf_exporter.py`**：新增 `user_settings.planner_weights` 与摊位 `heat_override`/`popularity_preset` 字段与迁移；35 列 `CSV_FIELDS` 及旧版 CSV/Sheets 兼容；新增 `GET/POST /api/settings/planner`（支持非落盘 `preview: true` 与范围校验 400）；`/api/route`、`/api/route/order`、Markdown 与 PDF 导出统一读取用户权重。
3. **`static/core/data_provider.js`**：离线 SQLite Schema 与 `ALTER TABLE` 迁移，`sync_meta` 持久化 `planner_weights`，Web 与 Android Provider 均提供 `getPlannerWeights` / `savePlannerWeights` / `previewPlannerWeights`。
4. **`static/index.html` / `static/app.js` / `static/styles.css`**：`⚙️ 规划设置` 弹窗（`#plannerDialog`，滑块+数字输入、默认提示、恢复默认、防抖实时 Top-10 排名/热度差异预览）；新增/编辑弹窗与地图浮层共用 `#boothHeatTemplate` 展示生效分与自动分；路线列表展示手动标记；零内联 `onclick=`，全量 `escapeHtml()`。
5. **`docs/skills/comiket-x-research/SKILL.md` / `docs/api.md` / `docs/design/architecture.md` / `tests/fixtures/golden_vectors.json` / `tests/test_m16_heat_weight_settings.py`**（11 项）及 `specs/m16-heat-weight-settings/{roadmap,testing}.md`。

## 基线与同步说明
- 独立 Verifier 已在干净 detached worktree（基于最新 `origin/main` `fd11e0b`）验证 `073085b`：123/123 OK、`node --check` OK、`check-privacy` / `check-spec specs/m16-heat-weight-settings` OK。
- `origin/main` 仍为 `fd11e0b`，分支提交 `073085b` 保持原样未改动。合入 `test/integration`（已含 M14 + M18）时，4 处文本冲突（`docs/api.md`、`static/core/data_provider.js`、`static/index.html`、`static/app.js`）均按「三方并存」合并：保留 M14 的预览/导入与可空社交指标哨兵 `-1`、M18 的多行 `links` 与本地粘贴弹窗、以及 M16 的 `#plannerDialog`/`#boothHeatTemplate` 与权重/热度字段。

## 测试同步摘要（详见 `specs/m16-heat-weight-settings/testing.md`）
- 功能分支 `feat/m16-heat-weight-settings`（`073085b`）：`python3 -m unittest discover -s tests` → **123 / 123 OK**；`node --check static/app.js static/core/router.js static/core/data_provider.js` OK；`check-privacy` / `check-spec specs/m16-heat-weight-settings` OK。
- 集成分支 `test/integration`（合入 archive + M14 + M18 + M16 全部 4 单后）：`python3 -m unittest discover -s tests` → **135 / 135 OK**；`node --check` / `check-privacy` / `check-spec specs/m16-heat-weight-settings` → OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-19）

审核基线: 073085ba1464e39e8d9dec2e6d690b949076e3ea

结论：**CHANGES_REQUESTED**。逻辑与需求一致，主要问题是要在最新 main（含 M14）上重整。

已核对、无问题：
- 权重：`validate_planner_weights` 只接受已知字段，数值有上下限，拒绝 `true/false` 和 NaN，各项不能全为 0；Python 与 `static/core/router.js` 共用黄金样例，结果一致。
- 缺省值：默认 `mean`，同一天有 3 条以上真实数据用当天均值，否则用全部日期，再没有就用 50，并在原因里标“(估算)”；手动热度分与热度档位优先于自动值。粉丝数为空（M14 引入的“未知”）也按缺失处理，不会报错。
- 安全：设置接口按用户隔离；预览列表里的画师名、展位号都经过 `escapeHtml`。
- 文档：新接口 `/api/settings/planner` 已写进 `docs/api.md`，SKILL.md 表头已同步。
- 测试：本分支 123 个 OK（装 / 不装 PyMuPDF）；`check-privacy` OK。

**R1【重要】与最新 main 冲突，无法合入。** 本分支基于 `fd11e0b`，M14 合入后在 `docs/api.md`、`static/core/data_provider.js` 冲突；与 M18 还在 `static/app.js`、`static/index.html`、`docs/design/architecture.md` 冲突。按排期请等 M18 合入后再 `git merge origin/main`。重点：`data_provider.js` 里 M14 把社交指标改成可为空、新增 `catalog_color_map`，本单新增 `planner_weights` / `heat_override` / `popularity_preset`，两边的离线建表和 `ALTER TABLE` 迁移都要保留；补一条测试：粉丝数为空的摊位在 Web 和离线端都按“估算”计算。

**R2【次要】一个坏值不应让整批导入失败。** `_parse_heat_override` / `_parse_popularity_preset` 遇到非法值直接抛错，CSV 或 Google 表格里只要有一格写错（比如手动热度写成“很热”），整次导入或同步都会失败。建议把非法值当作空值，并在导入预览里提示是哪一行。

非阻塞：README 使用说明请补“⚙️ 规划设置”和热度档位的用法。

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
