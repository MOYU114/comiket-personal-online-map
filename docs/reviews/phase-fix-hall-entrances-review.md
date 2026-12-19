---
phase: phase-fix-hall-entrances
specs:
  - specs/fix-hall-entrances
branch: fix/hall-entrances
integration_branch: test/integration
scope: venue
scope_exempt: static/core/data_provider.js, static/core/route_plan.js  # 跨范围共享文件说明：data_provider.js 仅增量透传 visit_starts / visit_ends / visit_starts_by_day / visit_ends_by_day 及离线导出参数，保证分馆入口出口在 Web/Android/Markdown 同构；route_plan.js 仅在路线计划读取中透传 visit_starts / visit_ends，让 M20 重读与确认后保留分馆选择并继续校验失效键，不改变锁、版本或同步语义。
reviewed_commit: 602693b9f08510957fc4ca6730b539dc189a5128
round: 1
status: READY_FOR_REVIEW
spec_partial: false
tests_synced: true
docs_exempt: ""
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T15:42:00+08:00
---

# Phase Fix Hall Entrances 评审单（分馆入口/出口选择、正式门位与未核实规则）

## 1. 提审范围与依赖

- **功能分支基线**：`fix/hall-entrances` 从 `origin/main`（`51145e7`）切出，本单审核提交 **`602693b9f08510957fc4ca6730b539dc189a5128`**。
- **集成测试**：已合入 `test/integration`（合并提交 `2101a1c`，合入时与已存在的 M17 PWA 改动在 `static/index.html`、`static/core/data_provider.js` 做最小冲突合并：同时保留 `offline.css` 与 `hall_entrances.css`、离线 `offlinePlanRoute` 回退与 `visit_starts` / `visit_ends` 参数透传）。
- **scope**：`scope: venue`。跨范围文件已登记在 `scope_exempt`：`static/core/data_provider.js`（offline scope）与 `static/core/route_plan.js`（editor scope），理由见 frontmatter 注释与下文「跨范围说明」。
- **规格**：`specs/fix-hall-entrances` 四件套及 `docs/api.md`、`docs/design/architecture.md` 已同步。

### 跨范围说明

- `static/core/data_provider.js`：分馆入口/出口选择必须经由既有 Provider 的 `planRoute`、`previewPlannerWeights`、`saveRouteOrder`、`exportMarkdown` 透传临时 `visit_starts` / `visit_ends` 和分日导出字段，Android 离线与 Web 共用同一请求/响应路径；仅增量扩展参数，不改离线同步、缓存或用户隔离逻辑。
- `static/core/route_plan.js`：M20 路线计划读取需要透传 `visit_starts` / `visit_ends` 给同构路由器，确认为入口/出口选择在编辑动线、重读和导出中保持一致；不改变锁对、版本冲突或站序校验规则。

## 2. 变更清单

1. **正式门位数据**（`data/event_config.json`）：`hall_entrances.doors` 的 11 个门位全部改为 `direction: "both"`、`status: "verified"`、`days: [1,2,3]`、`windows: [[0,330]]`，`evidence` 统一为「Big Sight 官方总图 + C109 会场图，进出共用门」；为 E1a–E3b 补齐 `x/y` 门槛坐标（与内侧 `ax/ay` 对齐），不加入东1–3 上沿外墙卷帘门。三张分馆图每天均可取得 11/11 入口与出口候选。
2. **入口/出口规则与首尾段**（`backend/hall_entrances.py`、`static/core/router.js`、`backend/router.py`）：Python/JS 同构实现门位筛选、馆内寻路和 `departure` / `exit_meters` / `exit_mins` / `exit_pts`。放宽规则：`verified` 与 `unverified` 均可作为候选，未核实门允许手动选择且 `arrival/departure.status` 返回 `unverified`，候选理由、界面与导出标「未核实」；自动排序仍将已核实门置于未核实门之前；只有关闭时段、方向不符、不可达、过期键或非法状态返回 400。出口步行在末摊排队离摊后计算并计入总步行、总时长和 `finish_clock`。
3. **分馆面板与持久化**（`static/core/hall_entrances.js`、`static/hall_entrances.css`、`static/index.html`、`static/app.js`、`static/mobile.js`、`static/core/map_viewport.js`）：支持本次入馆/出馆清单、圆形入口与方形出口门标、未核实虚线问号样式、点图预览虚线、确认/取消、恢复自动入口/出口；手选入口/出口与站序按日写入浏览器本地存储并在刷新后回读重新校验，失效项自动丢弃；M20 确认后重新套用有效选择；移动端触碰目标识别包含 `.hall-exit`；PDF 导出改为 POST 携带分日选择。
4. **导出与接口**（`backend/server.py`、`backend/exporter.py`、`backend/pdf_exporter.py`、`static/core/data_provider.js`）：`/api/route`、`/api/route/order`、`/api/export/markdown`、`/api/export/pdf`、权重预览与 Web/离线 Provider 支持 `visit_ends` / `visit_ends_by_day`；Markdown 输出「本次出馆」行，PDF 绘制出口折线与出口标记；`arrival` / `departure` 带 `status`，未核实门在导出中明确标注。
5. **文档与测试**：新增 `backend/hall_entrances.py`、`static/core/hall_entrances.js`、`static/hall_entrances.css`、`tests/test_hall_api.py`、`tests/test_hall_routing.py`；更新 `docs/api.md`、`docs/design/architecture.md` 及 `specs/fix-hall-entrances/{requirements,design,roadmap,testing}.md`、`specs/fix-hall-entrances/design/entrances.md`。补充合成出口/入口、未核实手选与自动优先级、正式门位配置、API 校验、离线/M20 及导出回归。

## 3. 测试记录

- `python3 -B -m unittest discover -s tests -q`（功能分支 `602693b`）：**Ran 285 tests — OK (skipped=9)**，0 失败。跳过项为环境未安装 PyMuPDF/浏览器等可选依赖用例。
- 同一命令（`test/integration` 合并提交 `2101a1c`）：**Ran 292 tests — OK (skipped=9)**，0 失败。
- `python3 -B -m unittest discover -s tests -p 'test_hall_*.py'`：**25/25**（`test_hall_routing.py` 18 项、`test_hall_api.py` 7 项）。
- `node tests/test_js_router_parity.js`：**M13_JS_PARITY_OK:pairs=11:steps=9:meters=2152**。
- `node tests/test_m20_route_editor.js`：通过（含未核实入口手选返回 `status: unverified`）。
- `python3 scripts/agent_guard.py check-branch` / `check-privacy` / `check-spec specs/fix-hall-entrances`、`git diff --check`：通过；`node --check` 覆盖修改与新增的 JS 文件通过。
- 边界说明：本环境无 Playwright/手机真机，未执行浏览器端点击、刷新持久化和 PDF 实际渲染截图；静态与 Node 同构测试覆盖，实机验收仍需补录。

## 4. Claude 评审意见区

（待 Claude 独立审查；如需修改请标注 `CHANGES_REQUESTED` 并编号列明。）
