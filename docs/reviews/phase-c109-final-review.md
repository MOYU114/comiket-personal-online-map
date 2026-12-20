---
phase: phase-c109-final
specs:
  - specs/m40-panel-resizer
  - specs/m36-offline-drafts
  - specs/m33-lane-graph
  - specs/m38-router-perf
branch: test/integration
scope: offline, venue
scope_exempt: static/core/panel_resizer.js static/panel_resizer.css tests/m40_panel_resizer_browser.js tests/m29_browser.js
reviewed_commit: 8e4a53f7d9b42ca54b8704ccf330e8dfe34cb123
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-20T16:00:10+08:00
screenshots_exempt: 四个已独立通过审核的模块整合终审，6 套真 Chrome 375px/1440px 浏览器回归与双环境 CI 均已全绿
---

# C109 最终合集评审单（M40 + M36 + M33 + M38）

#### 合入说明

按主管（jing）要求，将已完成独立审核的最后 4 个功能合并为单一终审 PR 一次性合入 `main`：
1. **M40 桌面端可拖拽调整面板大小**：主页面左右分栏与地图画布底边高度拖拽、动线编辑弹窗分栏拖拽、双击复位、`localStorage` 本机持久化、工具栏防竖排挤压、清单表头与列对齐、窄屏自动隐藏。
2. **M36 离线计划与跨设备恢复**：本地计划优先首画、离线草稿保存与恢复、四馆资源离线预缓存、保留 M31 启动保护、在线/离线动线编辑 `edit.version` 基线隔离防 409，并顺手修复整合联测中发现的在线刷新页面空白 bug（`static/app.js`）。
3. **M33 四馆双向路网**：基于 M32 正式 5601 格重建四馆双向路网（500 节点、858 双向边、11202 半格零碰撞接入，西馆 R3 中庭两横两纵），保留 M32 南馆缺图保护与单图就绪校验。
4. **M38 双端寻路性能优化**：在无固定门（M39）主线上整合 Python / Node 同构增量局部搜索与边界剪枝，双端逐字节一致；40 摊 `shortest` 实测 Python 19.8ms / Node 71.4ms，42 摊 `smart` 实测 Python 165.9ms / Node 50.3ms。

## 整合来源与独立审核留痕

四个模块在整合前均已通过 Gemini 独立审核（`APPROVED_TERMINATE`）：
- **M40**：`9246e4723e00122169a7225bcc3b31ab8453f38e`（Round 2 复审通过，见 `docs/reviews/phase-m40-review.md`，原 PR #15 已关闭并入本单）
- **M36**：`679e1d293eac4611c8f13a9a5cd2021ca62fdbf0`（独立审核与增量复核通过，见 `docs/reviews/phase-m36-review.md`）
- **M33 + M38**：`056d799f6b5736111d31d2e4ec04e077419e21ae`（独立审核通过，见 `docs/reviews/phase-m33-m38-review.md`）

## 冲突解决与联调修复记录（审核方完成）

基于最新 `origin/main`（`2223ee3`，含 M39 + M37 + M34 + 409 后端修复）顺序合并 M40 → M36 → M33+M38：
1. **M40 冲突（1 处）**：`docs/architecture/map-ui.md` 保留 M39 去门说明并追加 M40 分栏架构说明。
2. **M36 冲突（4 处）**：`docs/architecture/README.md`、`static/app.js`、`static/core/data_provider.js`、`static/core/route_plan.js` 合并保留 M39 无门参数、M37 `signal` 取消预览、M34 `endpoints` 离线预览及 M36 `ROUTE_BASELINE_REQUIRED` 409 防护。
3. **M33 + M38 冲突（7 处）**：`backend/router.py` 与 `static/core/router.js` 去除已由 M39 移除的 `halls` / `_has_hall_rules` / `hall_entrances` 依赖，保留空起点防御（`entry = {}` / `null`）与全部 M33 路网及 M38 增量优化；同步更新 `docs/api.md`、`specs/README.md`、`tests/test_hall_routing.py`、`tests/test_m20_group_cost.py` 并重新导出 `tests/fixtures/golden_vectors.json`。
4. **整合联测顺手修复（提交 `8e4a53f`）**：
   - 修复 `static/app.js`：在冷启动/刷新/切日尚无当日在线路线时保留本地首画，仅在已有同日有效在线基线时不覆盖，并在 `ui.route !== local` 时始终执行 `displayConfirmedRoute(route)`，根治在线刷新时清单区域空白的回归。
   - 对齐 `tests/m29_browser.js` 的东 1 横向泳道断言坐标为 M33 正式路网值（`45.25` / `56.3`），并在 `tests/m36_offline_browser.js` 等待 `#cmkConnection` 可见消除偶发时序竞争。

## 最终验证结论（Gemini 终审）

- **审查基线**：`8e4a53f7d9b42ca54b8704ccf330e8dfe34cb123`（分支 `feat/c109-final-bundle`，相对 `origin/main` `2223ee3` 0 合并冲突）
- **GitHub Actions 远端双环境 CI**：Run `50599099505` 全绿（`verify (with-pymupdf)` 59s 通过，`verify (without-pymupdf)` 55s 通过，含严格 40 摊 `<500ms` 门槛）
- **本机双环境与性能验证**：
  - `without-pymupdf` 54/54 模块通过、`with-pymupdf` 54/54 模块通过、`node tests/test_js_router_parity.js` 通过
  - `COMIKET_PERF_STRICT=1` 40 摊 shortest Python 19.8ms / Node 71.4ms，smart Python 420.6ms / Node 80.8ms；42 摊 shortest Python 26.5ms / Node 60.6ms，smart Python 165.9ms / Node 50.3ms
- **6 套真 Chrome 浏览器回归（375px + 1440px 全绿）**：
  - `tests/m40_panel_resizer_browser.js` ✅
  - `tests/m36_offline_browser.js` ✅
  - `tests/m36_merged_browser.js` ✅
  - `tests/m37_preview_browser.js` ✅
  - `tests/m34_browser.js` ✅
  - `tests/m29_browser.js` ✅
- **合规检查**：`check-privacy`、全部 4 个 Spec 目录 `check-spec`、全部静态 JS 语法检查、`sync_mobile_assets.py` 均通过，无隐私与 CSP 违规。
- **结论**：全部通过，准予通过看板合入脚本开单一总 PR 合入 `main`。

### 主管终审 · 走 GitHub PR（2026-12-20 16:00 开单）
合入脚本把本单做成 PR（分支 `merge/phase-c109-final`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
