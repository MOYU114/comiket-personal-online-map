# Venue 后续三项 · 执行路线图

[需求](requirements.md) · [设计](design.md) · [测试记录](testing.md)

分支 `feat/venue-followups` 基于 `origin/main`（`14468a6` 已含入口/出口修复），worktree 位于 `~/comiket-worktrees/feat-venue-followups`。scope: `venue`；跨范围接线在评审单 `scope_exempt` 列明。

## P1 · 当天起点统一到新门位（R1、R2）

- [x] 生产配置删除顶层 `entrances` / `default_entries`，`hall_entrances` 增加 `default_entries` 与 `legacy_entries`（7 个旧 ID 映射）。
- [x] `backend/hall_entrances.py` 拆出 `_valid_door_fields`，新增 `day_start_doors` / `normalize_entry_id` / `default_entry_id` / `resolve_day_entry`；`static/core/router.js` 同构镜像。
- [x] `plan_route`、`_read`(route_plan)、`static/core/route_plan.js`、`static/app.js` 改用新解析；GPS 临时起点保留 `configured_entry` 以正确清理到访键。
- [x] `backend/exporter.py` / `backend/pdf_exporter.py` 用 `default_entry_id` 推导每日入口；`static/core/realtime_reroute.js` 改用 `startOverride`。
- [x] 旧数据迁移：`route_plans` 读回即 `UPDATE`，JS 端读回即 `setMeta`；`__proto__` 等原型键在 JS 侧拒绝。
- [x] 保留其他届次/合成配置的旧 `entrances` 兼容分支；新增 `tests/fixtures/event_config_legacy.json` 作为历史配置基线供回归使用。

## P2 · 选择随账号保存（R3）

- [x] `user_settings` 新增 `venue_choices` 列（建表 + 迁移）与 `read/get/save_venue_choices`，按 `event_code` 分组。
- [x] `GET` / `POST /api/venue/choices`，`_normalize_venue_choices` 复用既有到访校验；POST 触发备份。
- [x] Web / 离线 Provider 增加 `loadVenueChoices` / `saveVenueChoices`；离线键 `venue_choices:<event>`。
- [x] `static/core/hall_entrances.js` 增加远端水合、本地→服务端上推、串行写链、竞态令牌与匿名本地存储。
- [x] 更新 `docs/api.md`、`docs/design/architecture.md` 的接口与会话边界说明。

## P3 · M20 第 4 期通行规则（R4、R5）

- [x] `event_config.passage_rules` 结构落位；C109 留 `rules: []`（无官方证据不臆造）。
- [x] `backend/router.py`：`_rule_point` / `_has_passage_rules` / `_rule_window_active` / `_match_rule_edge` / `active_passage_rules` / `_filtered_base_adj`；Dijkstra 走有向邻接，禁用同边直连与无向距离缓存。
- [x] `day` / `elapsed` / `map_id` 沿 `find_corridor_path` → `travel_cost` → `plan_route` strict mesh 透传。
- [x] `static/core/router.js` 完整同构镜像并导出 `activePassageRules`；修正 `static/core/coords.js` 的 `pyRound` 平局判定。
- [x] 只读展示：`passageInfo()` + `.hall-rules` 样式；不新增编辑 API。

## P4 · 回归、文档与提审（R6）

- [x] 新增 `tests/test_venue_followups.py`：门位与迁移、账号接口、离线 Provider、合成单向/封路规则的 Python/JS 一致性、导出一致性、只读面板源码守卫。
- [x] 修正受配置变更影响的历史用例（黄金向量、离线同构、M20 编辑器、M13 门位几何）并补齐 `tests/fixtures/event_config_legacy.json`。
- [x] 全量 Python 回归、`node --check`、`node tests/test_js_router_parity.js`、`node tests/test_m20_route_editor.js`；装与不装 PyMuPDF 两种环境各跑一次。
- [x] `agent_guard` 三项（`check-branch` / `check-privacy` / `check-spec`）、`git diff --check`、公共文件 120 行门禁与 scope 模拟。
- [ ] 提交并推送 `feat/venue-followups`；合入 `test/integration` 跑集成回归；写 `docs/reviews/phase-venue-followups-review.md`（`reviewed_commit` 填特性分支提交，`status: READY_FOR_REVIEW`），与集成改动同次推送。**不推 main**。
