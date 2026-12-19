# Venue 后续三项 · 详细设计

[需求](requirements.md) · [路线图](roadmap.md) · [测试记录](testing.md)

## 1. 配置数据结构

`data/event_config.json` 顶层删除 `entrances`、`default_entries`；`hall_entrances` 增加：

```json
{
  "event_code": "C109",
  "default_entries": {"1": "E1a", "2": "E1a", "3": "E7a"},
  "legacy_entries": {
    "e1_galleria": "E1a", "e1_wall": "E1a", "e2_galleria": "E2a",
    "e3_galleria": "E3a", "e7_south": "E7a", "w12_atrium": "W2a", "w3_corp": "W2a"
  },
  "doors": [ ... 11 个门，id/map_id/hall/label/sign/landmark/evidence/x/y/ax/ay/direction/status/days/windows ... ],
  "transfer_endpoint": "..."
}
```

`passage_rules` 与 `hall_entrances` 平级：

```json
"passage_rules": {
  "event_code": "C109",
  "rules": [
    {"id": "rule-1", "map_id": "e123", "kind": "one_way", "status": "verified",
     "from": {"x": 50, "y": 50}, "to": {"x": 75, "y": 50},
     "days": [1, 2], "windows": [[0, 330]], "evidence": "官方案内 …"}
  ]
}
```

- `kind`： `one_way` 或 `closed`（兼容 `type`）；`closed` 双向禁行，`one_way` 只封禁 `(to, from)`。
- `days` 缺省视为每日；`windows` 缺省视为全天；`status` 缺省 `verified`，非 `verified` 忽略。
- `from`/`to` 是地图百分比坐标，用 0.75 容差匹配 M13 nav 边端点，匹配不到则忽略该规则。
- `event_code` 必须与 `config.event_code` 相同且 `rules` 为非空数组，规则体系才启用；C109 当前为 `[]`（不启用）。
- `windows` 在 `elapsed` 未知时要求覆盖整日 `0..330`；`elapsed` 已知时按左闭右开区间判断。

## 2. 当天起点统一解析

`backend/hall_entrances.py` 与 `static/core/router.js` 同构实现四个纯函数：

| 函数 | 语义 |
| --- | --- |
| `day_start_doors(config, day)` / `dayStartEntrances` | 有同届 hall rules 时从 `doors` 取当日可用入向门；无 hall rules 时回退旧 `config.entrances`（兼容其他届次与合成测试配置）。 |
| `normalize_entry_id` / `_normalizeEntryId` | 按 `legacy_entries` 把旧 ID 映射成新门位 ID；JS 侧用 `Object.prototype.hasOwnProperty` 防止 `__proto__` / `constructor` 原型键。 |
| `default_entry_id` / `defaultEntryId` | 优先 `hall_entrances.default_entries[str(day)]`，校验为当日可用门；否则回退旧 `default_entries`，再否则取第一个可用门。 |
| `resolve_day_entry` / `resolveDayEntry` | 显式 ID → 迁移 → 当日可用门 / 旧 `entrances` 兼容 → 默认门；失败抛 `ValueError` / `Error("当天起点无效或当日不可用")`。 |

接线：

- `backend/router.py::plan_route` 用 `resolve_day_entry` 取代旧的 `entrances` / `default_entries` 查表；保留 `configured_entry` 供 GPS 临时起点清理「到访已失效」键（不能用被覆盖后的 `entry`）。
- `backend/route_plan.py::_read` 读取已保存 `saved.entry`，旧 ID 先 `normalize_entry_id` 并 `UPDATE route_plans SET plan=?`，再用 `resolve_day_entry(...).id`；异常统一转「该日入口或票种无效」。
- `static/core/route_plan.js` 的 `read` 用 `router.resolveDayEntry` 得到新 `entryId`，`saved.entry !== entryId` 时回写元数据。
- `backend/exporter.py` / `backend/pdf_exporter.py` 的每日入口由 `default_entry_id(cfg, day)` 推导，再叠加 `entries_by_day`，不再读顶层 `default_entries`。
- `static/app.js` 的「当天起点」下拉改用 `dayStartEntrances` + `defaultEntryId`；`static/core/realtime_reroute.js` 不再把 GPS 点注入 `config.entrances`，改用 `startOverride`，配置守卫放宽到 `hall_entrances` / `passage_rules`。

## 3. 账号级选择持久化

### 服务端

- `user_settings` 增加 `venue_choices TEXT NOT NULL DEFAULT '{}'`（含建表与迁移）；内容按届次分组：`{"C109": {"starts": ..., "ends": ..., "orders": ...}}`。
- `backend/db.py`：`read_venue_choices` / `get_venue_choices` / `save_venue_choices`，读时容忍损坏 JSON 并补齐三个子对象。
- `GET /api/venue/choices` → `{event, choices}`；`POST /api/venue/choices` → 校验后保存并 `schedule_gcs_backup()`，返回 `{event, choices}`。均要求登录，按 `user_id` 隔离。
- `backend/server.py::_normalize_venue_choices`：只接受 `starts` / `ends` / `orders`；日期键限 `"1"`/`"2"`/`"3"`；`starts`/`ends` 复用 `_validate_visits` / `_validate_visit_ends`；`orders` 为不重复字符串数组；空值省略。非法返回 400。

### 前端 / 离线

- Web Provider 增加 `loadVenueChoices()` / `saveVenueChoices(choices)`（GET / POST `/api/venue/choices`）。
- 本地/离线 Provider 增加同名方法，键 `venue_choices:<event>`，走 `_getMeta` / `_setMeta`。
- `static/core/hall_entrances.js`：
  - `storeKey()` 支持匿名：`...:<event>:anonymous`；未登录仍只写 localStorage。
  - `loadServerChoices()` 用 `hydrateToken` 防竞态；远端有数据则覆盖本地并回写本地缓存，远端为空而本地有数据则 `persistChoices()` 上推。
  - `persistChoices()` 本地落盘 + 登录后串行 `provider.saveVenueChoices(payload)`（吞错不阻塞 UI）；导出 `flushChoices()` 便于测试等待写链。
  - `scheduleRefresh()` 校验 owner/event 未变再调用 `refreshRouteAndRender()`。

## 4. 通行规则（有向图）

`backend/router.py` 与 `static/core/router.js` 一一对应：

| 函数 | 语义 |
| --- | --- |
| `_has_passage_rules` | 同届 + 非空 `rules` 才启用；启用时全局禁用「同 corridor edge 直连」快捷路径。 |
| `active_passage_rules` / `activePassageRules` | 按 `map_id`、`status`、`days`、`windows`、规则 ID 去重、坐标匹配筛选，返回带 `u` / `v` 的活动规则。 |
| `_filtered_base_adj` | 在缓存的无向 `_build_base_adj` 上删除被禁方向：`one_way` 删 `(v,u)`，`closed` 删双向，得到有向邻接表。 |
| `_find_nav_mesh_path` | 新增 `map_id` / `day` / `elapsed` 参数；`map_id` 未传时从起/终点推断，用 `_filtered_base_adj` 做 Dijkstra。 |
| `find_corridor_path` | 新增 `day` / `elapsed` 并透传。 |
| `travel_cost` / `plan_route` | 把当前日与已知时刻（未知传 `None`）透传到寻路；严格网格分支同样透传 `mapId` / `day` / `elapsed`。 |
| `_build_distance_cache` | 有规则时直接返回空缓存，避免用无向预计算距离绕过规则；所有距离改为实时 `find_corridor_path`。 |

**导出一致性**：`plan_route` 返回的 `corridor_pts` 已按规则计算，Markdown/PDF 直接复用 `route["steps"]`，因此无需额外导出侧规则处理；入口默认由 `default_entry_id` 提供。

**只读界面**：`static/core/hall_entrances.js` 的 `passageInfo()` 在分馆面板追加 `<details class="hall-rules">`，列出类型、地图、状态、日期、时段、依据并标注「只读」「编辑入口归动线编辑器」；`static/hall_entrances.css` 加样式。所有动态文本经 `escapeHtml`。无任何写入接口。

## 5. 边界与风险

- 动态点挂接（起终点连到 nav 边两端）本身是双向链接，规则只对**基础 nav 边**生效；测试因此把规则放在通道中段而非挂接端点旁。
- `pyRound` 的 `ndigits=0` 必须按精确二进制平局判断，否则 55.49999999999999 会被 JS 误判为 55.5 而取 56，造成 Python/JS 总步行分钟数不一致（`static/core/coords.js` 已修正）。
- 规则不写死在代码里，只由 `event_config` 驱动；换届次时 `event_code` 不匹配自动失效。
- 服务端选择只保存用户已做的选择，不保存摊位、坐标或票据；GCS 备份按既有账号备份流程触发。
