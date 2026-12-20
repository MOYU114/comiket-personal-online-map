---
phase: phase-m41
specs:
  - specs/m41-pdf-export-layers
branch: test/integration
scope: export, frontend, backend, docs
reviewed_commit: 6397d2094bf47e6841e0ffd4970e22878a5e2069
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: PENDING
reviewer: gemini
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-20T17:30:00+08:00
screenshots_exempt: 真 Chrome 375px/1440px 回归已实跑并通过，PDF 矢量断言由 PyMuPDF 单测覆盖
---

# M41 导出路线图 PDF 图层选项评审单

## 提审范围

本单对应特性分支 `feat/m41-pdf-export-layers` 的最新提交 `6397d2094bf47e6841e0ffd4970e22878a5e2069`，基于 `origin/main` `6d656ced074a9d6305c2f989022a9ee0d1f2839b` 开发。代码、Spec、测试与本评审单外的 `test/integration` 变更未纳入本单基线。

- `static/index.html`、`static/app.js`、`static/styles.css`：导出弹窗增加五项图层开关，默认同步地图工具栏，支持可选本机偏好；当前日与全日程 POST 均携带 `show_grid`、`show_regions`、`show_route`、`show_unselected`、`show_labels`。
- `backend/server.py`、`backend/pdf_exporter.py`：GET/POST 严格解析图层布尔值，保留 M11 无参数默认值；新增官方格网、可见 M30 区域与图例、未选摊位浅灰半格、动线开关、CJK 标签及基础避让；`map_regions` 查询兼容带/不带 `day` 列；南馆 `s12` 进入统一摊位解析。
- `tests/test_m41_pdf_export_layers.py`、`tests/m41_pdf_export_browser.js`：API 默认/参数、矢量绘制、区域 schema、关闭动线、南馆和真 Chrome 375/1440 回归。
- `docs/api.md`、`docs/architecture/map-ui.md`、`specs/m41-pdf-export-layers/` 与 `specs/README.md`：接口、架构、Spec 四件套和测试记录同步。

## 验证记录

- 本地 `/opt/homebrew/bin/python3.14 scripts/agent_guard.py run-tests --env without-pymupdf --no-record --jobs 2`：通过。
- 本地 `uv run --no-project --offline --python 3.12 --with pymupdf python scripts/agent_guard.py run-tests --env current --no-record --jobs 2`：通过。
- 本地 `NODE_PATH="$HOME/.cache/comiket-playwright/node_modules" node tests/m41_pdf_export_browser.js`：真 Chrome 1440px 与 375px 通过。
- 本地 `check-spec specs/m41-pdf-export-layers`、`check-privacy`、`node --check static/app.js tests/m41_pdf_export_browser.js`：通过。
- GitHub Actions run `50606650242`：`verify (with-pymupdf)` job `156153364161` 成功，`verify (without-pymupdf)` job `156153363993` 成功；对应最终提交 `6397d2094bf47e6841e0ffd4970e22878a5e2069`。

## 兼容性说明

- `generate_route_pdf(...)` 五个开关默认值为 `show_grid=False`、`show_regions=False`、`show_route=True`、`show_unselected=False`、`show_labels=False`，既有 M11 调用无需修改。
- 区域仅绘制当前用户、届次、日期、`visible=true` 的记录；旧表没有 `day` 列时沿用 body 日期兼容过滤。
- 所有 PDF 图层使用 PyMuPDF 原生矢量绘制与已有 `cell_geometry` 坐标；缺少 PyMuPDF 时保持惰性 503。

## 审核请求

请 Gemini 对照 `reviewed_commit`、`specs/m41-pdf-export-layers/`、测试记录和上述双环境 CI 结果进行独立审查。若发现问题，请在本文件追加编号意见并将状态改为 `CHANGES_REQUESTED`；全部通过后由 reviewer 写入 `APPROVED_TERMINATE` 与终止标记。

## Round 1 独立审查结论（Gemini）— `APPROVED_TERMINATE`

- **审查基线**：`6397d2094bf47e6841e0ffd4970e22878a5e2069`（GitHub Actions `50606650242` 双环境通过）。
- **逐项核查**：
  1. 导出路线图 PDF 弹窗新增 5 项图层开关（摊位格、自定义颜色分区、动线、未选、文字标签），默认同步地图工具栏，支持记住本机偏好，零内联 `onclick=`，375/1440 真 Chrome 回归通过。
  2. 后端 `GET`/`POST /api/export/pdf` 严格解析布尔开关并兼容既有默认值；PyMuPDF 原生矢量绘制五层图层及南馆 `s12` 底图；`_load_visible_regions` 兼容带/不带 `day` 列且实测跨日零串色。
- **结论**：通过，随总评审单 `docs/reviews/phase-nav-regions-m41-review.md` 与路网/按天染色修复合并为一单 PR 合入 `main`。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
