---
phase: phase-venue-followups
specs:
  - specs/venue-followups
branch: test/integration
integration_branch: test/integration
scope: venue
scope_exempt: backend/route_plan.py, static/core/data_provider.js, static/core/route_plan.js  # 跨范围接线说明：backend/route_plan.py（editor）只在 _read 中用 normalize_entry_id / resolve_day_entry 迁移已保存的旧起点并 UPDATE route_plans，不改锁、版本与站序语义；static/core/data_provider.js（offline）只新增 loadVenueChoices / saveVenueChoices 两个 Provider 方法与 venue_choices:<event> 元数据键，不改离线同步/缓存/用户隔离；static/core/route_plan.js（editor）只在 read 中用 router.resolveDayEntry 校验入口并回写 saved.entry，不改锁对、草稿或版本冲突规则。
reviewed_commit: 760a84935eed6232c45af5e2c83f7b53086b0dd7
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
updated_at: 2026-12-19T17:40:00+08:00
---

# 评审单：Venue 后续三项（当天起点门位、账号级选择持久化、M20 第 4 期通行规则）

## 1. 提审范围与依赖

- **功能分支基线**：`feat/venue-followups` 从 `origin/main` 切出，提审前已 `git rebase origin/main` 到最新基线 **`ba9b23d`**（含 `phase-m17-p1`、`phase-chore-submit-check`、`phase-fix-perf-benchmark-ci-only`），无冲突；本单审核提交 **`760a84935eed6232c45af5e2c83f7b53086b0dd7`**（特性分支提交，非 `test/integration` 合并提交）。
- **集成**：已用 `git merge --no-ff feat/venue-followups` 合入 `test/integration`，无冲突；`test/integration` 原有 M22 清单合并、M20 P3 R2、M23 半格等改动保持不动。
- **提审自检（AGENTS.md 4.6）**：`run-tests` 已按 `760a849` 记录 `with-pymupdf` / `without-pymupdf` 双环境通过；`check-submit` 对基线、范围与测试记账全部通过。
- **scope**：`scope: venue`。`specs/`、`docs/`、`tests/` 为共享目录；3 个跨范围文件登记在 `scope_exempt`，理由见 frontmatter 与下文。
- **规格与文档**：`specs/venue-followups/{requirements,design,roadmap,testing}.md` 四件套、`specs/README.md` 索引、`docs/api.md`（`/api/venue/choices`、`passage_rules`、新门位起点与迁移）、`docs/design/architecture.md`（第 3 节更新 + 第 4 节有向图）已同步。
- **整单提审**：三项需求一次性完成，未分期，`spec_partial: false`。无外部阻塞项。

### 跨范围说明

- `backend/route_plan.py`（editor）：`_read` 读取 `saved.entry` 时调用 `normalize_entry_id` 迁移旧 ID，命中则 `UPDATE route_plans SET plan=?`，再用 `resolve_day_entry(...).id`。仅涉及起点校验与迁移，不触碰 `locked_legs`、`version`、`context_changed` 或确认/草稿流程。
- `static/core/data_provider.js`（offline）：Web Provider 增加 `GET` / `POST /api/venue/choices`；本地/离线 Provider 增加同名方法，键 `venue_choices:<event>`，走既有 `_getMeta` / `_setMeta` 与 `serialized(...)`。不改离线同步、Service Worker、缓存或用户隔离逻辑。
- `static/core/route_plan.js`（editor）：`read` 用 `router.resolveDayEntry` 取代 `config.default_entries[day]` / `config.entrances[entryId].days` 查表，若 `saved.entry` 变化则 `setMeta` 回写。锁对、版本冲突与站序校验规则未改动。

## 2. 变更清单

1. **当天起点新门位与迁移**（`data/event_config.json`、`backend/hall_entrances.py`、`backend/router.py`、`backend/route_plan.py`、`backend/exporter.py`、`backend/pdf_exporter.py`、`static/core/router.js`、`static/core/route_plan.js`、`static/app.js`、`static/core/realtime_reroute.js`）：删除顶层 `entrances` / `default_entries`；`hall_entrances` 增加 `default_entries`（`E1a`/`E1a`/`E7a`）与 `legacy_entries`（7 个旧 ID 映射）。新增同构的 `day_start_doors` / `normalize_entry_id` / `default_entry_id` / `resolve_day_entry`；`plan_route`、`read_route`、离线 `route_plan.js`、Markdown/PDF 导出与「当天起点」下拉统一使用该解析；旧数据读回即迁移并回写。`plan_route` 保留 `configured_entry`，GPS 临时起点仍正确清理到访键；JS 查表用 `hasOwnProperty` 拒绝 `__proto__` / `constructor`。
2. **账号级入口/出口选择**（`backend/db.py`、`backend/server.py`、`static/core/data_provider.js`、`static/core/hall_entrances.js`）：`user_settings` 增加 `venue_choices` 列（建表 + 迁移），按 `event_code` 分组；`GET` / `POST /api/venue/choices` 需登录、按 `user_id` 隔离，`_normalize_venue_choices` 复用既有到访校验，POST 触发 GCS 备份；前端远端水合（竞态令牌）、本地→服务端上推、串行写链与 `flushChoices()`，未登录仍用 `localStorage` 匿名键。
3. **M20 第 4 期通行规则**（`data/event_config.json`、`backend/router.py`、`static/core/router.js`、`static/core/coords.js`、`static/core/hall_entrances.js`、`static/hall_entrances.css`）：`passage_rules` 支持 `one_way` / `closed`，带 `days` / `windows` / `status` / `evidence` / `map_id`；`active_passage_rules` 与 `_filtered_base_adj` 生成有向邻接表，`day` / `elapsed` / `map_id` 沿 `find_corridor_path` → `travel_cost` → `plan_route`（含 strict mesh）透传；启用时禁用同边直连与无向距离缓存。C109 当前 `rules: []`，不新增无官方依据的规则。分馆面板以只读 `<details class="hall-rules">` 展示，编辑入口归 editor，无写入接口。`pyRound(ndigits=0)` 改为精确二进制平局判断，修复 Python/JS 总步行分钟数差 1。
4. **测试与文档**：新增 `tests/test_venue_followups.py`（12 项）与 `tests/fixtures/event_config_legacy.json`（旧配置基线）；适配 `test_hall_api.py`、`test_hall_routing.py`、`test_nav_mesh_routing.py`、`test_m3_android_offline.py`、`test_m20_route_editor.py`、`test_m20_route_editor.js` 的历史用例；`specs/venue-followups` 四件套与 `docs/api.md`、`docs/design/architecture.md`、`specs/README.md` 同步。

## 3. 测试记录

| 命令 | 特性分支 | `test/integration` |
| --- | --- | --- |
| `python3 -m unittest discover -s tests -p 'test_*.py'`（PyMuPDF 已装） | 317 项通过，跳过 1 | **341 项通过，跳过 1，0 失败** |
| `PYTHONPATH=/tmp/nofitz python3 -m unittest discover -s tests -p 'test_*.py'`（模拟未装 PyMuPDF） | 317 项通过，跳过 9 | **341 项通过，跳过 9，0 失败** |
| `node tests/test_js_router_parity.js` | `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2159` | 同左，通过 |
| `node tests/test_m20_route_editor.js` | 通过 | 通过 |
| `node --check`（改动的 JS） | 通过 | 通过 |
| `python3 scripts/agent_guard.py check-branch` / `check-privacy` / `check-spec specs/venue-followups` | 三项 OK | 三项 OK |
| `git diff --check` | 通过 | 通过 |

- **范围门禁**：按 `~/comiket-dashboard/scopes.json` 模拟 `_scope_gate`，31 个改动文件无越界，3 个 `scope_exempt` 文件逐项登记理由。
- **公共文件 120 行**：`backend/db.py` 51 行、`backend/server.py` 46 行、`static/app.js` 8 行，均低于 120 行；样式写在 `static/hall_entrances.css` 而非 `styles.css`。
- **新增回归**：`tests/test_venue_followups.py` 覆盖配置/门位/迁移/原型键、`/api/venue/choices` 隔离、分组、非法 body、离线元数据键、合成 `one_way` / `closed` 规则的 Python/JS 一致性（路径、米数、分钟数、`planRoute`、Markdown 导出）、规则作用域、C109 空规则不变、只读面板源码守卫。

## 4. 请 Claude 审核的重点

1. 新门位起点解析在 Web、Android 离线、Markdown/PDF 与旧数据迁移路径上是否同构且无遗漏的旧 `entrances` 依赖。
2. `/api/venue/choices` 的按用户/届次隔离、校验边界与前端水合竞态、本地→服务端上推是否有越权或覆盖风险。
3. 通行规则的有向邻接、时段/日期作用域、距离缓存禁用与 `pyRound` 修正是否保持 Python/JS 精确一致；C109 留空是否确实不改变现有结果。
4. 只读界面是否无任何编辑/写入入口，跨范围 `scope_exempt` 理由是否充分，公共文件是否只做接线。

**状态**：`READY_FOR_REVIEW`，等待 Claude 首轮独立审核。implementer 不推 `origin/main`、不改 `supervisor_signoff`，终审状态与终止标记仅由 reviewer 写入。
