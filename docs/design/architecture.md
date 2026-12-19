# 跨模块整体架构设计（PC Web / Mobile Web / Android Offline App）

## M30 · 摊位区域标记

`static/core/region_cells.js` 建立真实格键索引、手势历史与分组路径，`region_editor.js` 将选择、管理、预览接到 M15 视口和 M20 灰格之上，个人半格与路线仍在上层。`region_store.js` 在现有 IndexedDB meta 按用户/届次/地图保存快照及待同步变更，`backend/regions.py` 在已认证会话中校验官方键、逐 ID 合并到 map_regions；版本和时间由服务端生成。SW 预缓存模块，断网时读取本机副本，回网重传。区域不进入个人清单、路网或寻路输入。

## 1. 多端共享核心架构

```mermaid
flowchart TB
    subgraph SharedCore["共享核心层（单仓库单一真源）"]
        UI["响应式 UI + 底部抽屉 + 手势引擎\n(static/index.html · styles.css · app.js)"]
        VecMap["真矢量地图引擎\n(官方 PDF→SVG + 原生 SVG viewBox 缩放)"]
        CoreEngine["同构业务核心（Python + JS 对齐测试向量）\n坐标解析 coords · 走廊 Dijkstra + 热度路由 router · 校准 Homography"]
        Adapter["统一 DataProvider 抽象接口"]
    end

    subgraph WebRuntime["PC / 手机 Web 端 (Cloud Run)"]
        WebProv["WebApiProvider (REST + HttpOnly Cookie)"]
        PyBackend["Python ThreadingHTTPServer + SQLite + GCS + Per-User Sheets"]
    end

    subgraph AndroidRuntime["Android 离线 App 端 (Capacitor APK)"]
        AndProv["AndroidSqliteProvider (@capacitor-community/sqlite)"]
        LocalIO["本地 CSV/JSON 导入导出 + 联网按需云端双向同步"]
        GPS["Android 原生 GPS + 罗盘朝向 + Big Sight 单应性校准"]
    end

    UI --> VecMap
    UI --> CoreEngine
    UI --> Adapter
    Adapter --> WebProv --> PyBackend
    Adapter --> AndProv
    AndProv --> LocalIO
    UI --> GPS
```

## 2. 模块边界与依赖关系

- **M21（展位选择、查重和回填）**：`static/core/booth_selector.js` 按当届 `booth_halls` 和 M8 格库校验展馆、区块、编号与席位，二级确认只返回地址。`static/app.js` 维护一级会话和地图视图快照，M15 点格、M18 粘贴与编辑共用预览；按会话、日期和请求次序丢弃迟到响应。`static/core/booth_form.js` 区分固定编辑与可撤销回填，生成带版本的差量更新。`static/core/booth_identity.js` 在 Web 与离线端按届次、参展日和整桌重叠关系筛选候选；`backend/booth_identity.py` 在服务端解析、校验地址与重叠。写入时由 `backend/db.py` 或 `static/core/data_provider.js` 在当前用户库的 SQLite 事务内重新检查版本和占用；未知席位不会推定为整桌。共享资源由 `scripts/sync_mobile_assets.py` 同步，不打包个人数据。
  - M21 前只有 C109。Web 与 Android 都在首次增加 `booths.event_code` 列时，给原有行补记当前届次，保留 ID、写入版本及手排顺序。已有该列的库不重复回填，不改写其他届次。加载清单和同步无需人工确认。新用户示例行不参与占用判定，真实同址新增与示例并存。
- **M14（清单导入）**：`backend/catalog_csv.py` 与 `static/core/catalog_csv.js` 解析チェックリスト和通用表，按活动日期、M8 格库和用户配色生成预览。Web 确认后经 `backend/db.py` 合并或覆盖，离线 `static/core/data_provider.js` 写入 SQLite。原始文件不落盘，额外列只取 HTTP(S) 链接。空展位标记为 `pending` 并排除出路线。两端共用 `tests/fixtures/catalog_golden.csv`。
- **M12（半格精确涂色）与摊位格几何**：`backend/cell_geometry.py` 与 `static/core/cell_geometry.js` 为 Python 与前端共享的同构半格几何计算模块，基于 M8 官方摊位格模型计算 `a` / `b` / `ab` 精确多边形与标注位置，同时服务 Web 地图叠加层与 PDF 导出。
- **M23（半格逆时针划分方向）**：岛摊按外圈逆时针编号，`backend/cell_geometry.py::island_half_cell_dir()` 统一给出顶/底端行竖切（a 右/左、b 左/右）与左右列中间行横切的 `dir`；`scripts/build_booth_cells.py` 据此重算 `data/booth_cells_C109.json`（东123/东7/西12 全量），地图涂色、M21 面板、路线终点与 PDF 导出均按新 `dir`/`a`/`b` 解析。壁摊、门摊沿墙面逆时针方向先 a 后 b。
- **M11（高清矢量路线图 PDF 导出）**：`backend/pdf_exporter.py` 基于 PyMuPDF（`fitz`）与 `backend/cell_geometry.py`、`backend/router.py` 直接在官方底图 PDF 上叠加半格色块、编号徽标与路线折线，无需无头浏览器即可导出可打印的 Web Catalog 风格矢量 PDF。
- **X 链接与文本解析**：`static/core/x_parser.js`（与后端 `backend/x_fetcher.py` 规则对齐）在前端支持从 X 链接与手动粘贴文本中即时提取日程、展馆与展位号，用于离线与锁推兜底解析。
- **M18（粘贴识别）**：使用 `static/core/booth_text_parser.js` 在本地按行提取展位、日程、名称与链接。`backend/booth_text_parser.py` 使用同一套黄金样例，`x_parser.js` 与 `x_fetcher.py` 为旧入口保留兼容默认值。Web 通过 `GET /api/booth-cells` 加载当前届公开格库，离线端读取打包资源。预览复用 `coords.js` 与 `cell_geometry.js`，仅保存时向 `POST /api/booths` 提交确认后的表单字段，链接抓取需单独触发。

- **M17（iOS PWA 离线增强，Phase 1）**：面向 iPhone Safari「添加到主屏幕」的零费用离线方案（Phase 2 Capacitor TestFlight 打包本单不做）。`static/sw.js` 以 `cmk-static-v<version>` 版本化缓存缓存应用壳与 3 张官方矢量底图、`booth_cells_C109.json`、`nav_graph_C109.json` 与全部前端 JS/CSS，激活时清理旧版缓存；`/api/*` 一律不写入 Cache Storage（`/api/auth/*`、`/api/cloud/*`、`/api/booths` 等严格 Network-Only）。`static/core/idb_store.js` 负责按登录用户 ID 隔离的 IndexedDB 快照、`pendingOps` 写队列、永久 4xx 同步失败记录（`sync_failures`，DB v2）与登出清库；`static/core/data_provider.js` 的 Web Provider 在断网时读取快照、把局部 `PATCH`（已买/备注等）按序入队并复用同构 `router.js` 重算路线，恢复联网后按序重放并刷新快照；遇网络/5xx/401/408/429 保留队列稍后重试，遇 404/400 等永久 4xx 记录原因并继续重放后续条目。`static/core/idb_offline_ui.js` 注册 Service Worker、展示上次同步时间/待同步数/未同步修改数及原因、提供「预热离线包」「立即同步」与登出前先同步/未同步确认、仅 iOS Safari 非独立模式可见的可关闭「添加到主屏幕」提示；样式位于 `static/offline.css`。`backend/server.py` 仅对白名单公开数据文件开放只读 `/data/<file>`（供 Service Worker 缓存），并为 `/sw.js` 设置 `Service-Worker-Allowed: /` 与 `no-cache`，不改动 CSP。
- **P0 修复（2026-12-19，部署后手机空白）**：`backend/server.py` 启动时对 `static/` 全部文件与 `data/*.json|*.svg` 计算内容哈希（`compute_build_id`，可用环境变量 `CMK_BUILD_ID` 覆盖），下发 `/sw.js` 与 `/index.html` 时替换 `__CMK_BUILD__` 占位符。Service Worker 缓存名含该哈希，任何前端或数据改动都会让 `sw.js` 字节变化，触发新 SW 安装（`cache: "reload"` 预缓存）并清理旧缓存；导航与应用壳改为 Network-First（4 秒超时后才回退缓存），在线时页面始终与当前部署的 API 匹配，离线仍用同一版本的完整预缓存；`index.html` 引用的每个脚本/样式都必须在预缓存清单内（测试强制）。`static/core/startup_guard.js` 在所有样式与脚本之前加载：启动前出现同源脚本错误或加载失败、或 `boot()` 失败时，在线则自动清掉 Service Worker 与 `cmk-static-v*` 缓存并重新加载一次（同一构建同一标签页只做一次，不碰 IndexedDB 中的清单与离线修改），再失败或离线时显示「页面没有正常加载」面板（修复并重新加载 / 重新加载），不再留下空白主界面。`/api/auth/me` 新增 `session_expired`（带了会话 cookie 但服务器不认），前端据此明确提示「登录状态已过期，请重新登录」。
- **M0（治理与门禁）**：所有后续模块的前置底座，定义 `AGENTS.md`、Spec 目录规范、`agent_guard.py` 与 CI 流水线。评审截图工具 `scripts/review_screenshots.py`（+ `review_screenshots.js`，入口 `agent_guard.py screenshot`）在本机用临时数据库和一次性示例账号起服务，按手机 375 / 桌面 1440 截图，只用于开发和评审，不随生产部署启用。
- **M1（移动端适配）与 M2（真矢量缩放）**：可并行开发；M1 专注布局/手势/底部抽屉/PWA，M2 专注 SVG 底图管线与 `viewBox` 渲染，两者在 `mapStageWrap` 交互层解耦对接。
- **M3（Android 离线端）**：依赖 M1 + M2 完成后的移动端矢量体验，引入同构 JS 寻路引擎、`DataProvider` 适配层与 Capacitor Android 工程 + GitHub Actions APK 自动打包。
- **M16（热度设置）**：`backend/router.py` 与 `static/core/router.js` 在单个用户的清单内按天计算缺失项的估算值，样本不足时扩大到该用户全部天数。服务端从 `user_settings.planner_weights` 读取参数，离线端从本地 SQLite 读取。预览只计算路线，保存后调序和导出共用设置。手动分与档位随清单同步，个人权重不写入共享表格。
- **M4（GPS 定位与保底路线跟随）**：基于 M2 的地图坐标空间与 M3 的 Android 定位能力，提供自由开关、Big Sight 坐标校准与蓝点跟随（不破坏既有路线）。
- **M5（实时动态路径重算）**：建立在 M4 实时位置与现有热度/时间路由模型之上，以实验性双模式开关形式提供非破坏性重算建议。
- **M20（动线编辑，第 1～3 期）**：`static/core/route_editor.js` 管理可撤销的内存草稿、请求序号、手绘路径与显示偏移，`static/core/route_editor_ui.js` 连接全屏编辑弹窗、动线列表、地图卡片、切日保护与全局偏好；`static/core/manual_route_editor.js` 负责 M13 导航图泳道合并、吸附、按路网最短路拼接途经点、按路口切分的过道段区块假名与隔断计算，`static/core/route_editor_map.js` 负责弹窗地图的泳道分线、摊位格叠加、区块假名和途经点拖动，`static/route_editor.css` 承载编辑弹窗与叠加样式。地图和动线列表可以显示 `ui.routeDraft`，GPS、回放、导出和同步不消费草稿。M5 临时建议不能拆锁，M16 保存权重不重排确认版。手绘 `manual_paths` 与途经点在 Web 与离线 Provider 同构校验（服务端按 `waypoints` 用 M13 路网重新生成 `pts`、拒绝穿格、重算绕行里程/时间，读取已存方案时逐段容错丢弃失效段并在成员关系变更时清理）；出口、馆间连接与局部通行规则归 `fix/hall-entrances`（venue），编辑模块只读取其路线结果（如末站 `departure`）。
  - `backend/route_plan.py` 与 `static/core/route_plan.js` 重建当天目标、核对版本及有向锁，对调用方只接受 ID。M13 寻路器提供接入边、经过顶点、原始路径及展示折线；重新计算与已存走法不一致时标为失效而非静默覆盖。`backend/route_groups.py` 与 `static/core/route_groups.js` 以未选站、已买站、部分命中链为边界，把完整链作为整体比较，复用热度成本与路网距离缓存并重新仿真时间线。
  - Web 的 `route_plans(user_id,event,day)` 和独立 `route_preferences(user_id)` 与 `booths.route_order` 在同一 SQLite 事务更新。离线的展位和动线共用 `static/core/data_provider.js` 的连接与按库串行的写队列，由 `static/core/route_native.js` 在 Capacitor 下接入本地清单与打包路网。`sync_meta` 按届次/日期存计划，独立键保存全局偏好，在同一事务内复核、确认和推进同步版本。旧表不承载完整方案；外部清单覆盖后按已确认 ID 顺序投影，新站追加，缺失的锁端点等待显式解锁。
  - M21 与 M20 使用相同的届次边界和记录版本。未归属记录不参与当日动线；调整站序时刷新记录版本，移动展位时核对锁定端点。页面在编辑动线与选图改位之间互斥，按日期和请求序号丢弃迟到的预览。
- **M22（清单合并与插队排序）**：`static/core/route_editor_list.js` 把「参展清单 & 优先级同步表」与「顺序 + 勾选已买表」合为 `#listContainer` 中的一张表，并以 `routeEditor.visible().steps` 为唯一站序真值（列表顺序即优先级顺序）。其纯函数 `destinations()` / `resolvePosition()` / `apply()` 复用 `static/core/route_groups.js` 枚举「移到第 N 位」目的地，供表格数字输入、表格下拉与地图弹窗 `#popMoveTo` 共用；改序统一走 `route_editor_ui.js` → `route_editor.js` 的 M20 草稿预览与确认，不直接写库。跨天行不参与插队，已买站与锁链沿用 M20 保护规则。样式在 `static/route_editor.css`，`static/app.js` / `index.html` / `mobile.js` 仅接线；`scripts/sync_mobile_assets.py` 按既有规则把新模块与 CSS 同步到 Android 离线端。
- **M13（官方通道导航图与零穿墙路径规划）**：由 `scripts/build_nav_graph.py` 结合 `data/booth_cells_C109.json` 与 `data/nav_obstacles_C109.json` 生成 `data/nav_graph_C109.json`（并由 `scripts/verify_nav_graph.py` 生成叠图自检），`backend/router.py` 与 `static/core/router.js` 同构执行朝向感知无碰撞边挂载与 Dijkstra 寻路，并经 `GET /api/nav-graph` 与 `scripts/sync_mobile_assets.py` 同步至 Web 与 Android 离线端。
- **M15（以地图为主的编辑交互与点选添加）**：新增 `static/core/map_editor.js` 纯核心引擎（2×2% 空间网格索引、双级 LOD 合批 SVG 格线、`pan`/`add`/`select` 交互状态机、框选几何、平移惯性与路由调序辅助）及 `GET /api/booth-cells` 懒加载接口，与 M12 半格涂色、M1 移动端底部抽屉及 M18 粘贴识别无缝协同。

## 3. 分馆入口、出口与到访首尾段（Issue #1）

**配置与通行条件**　`data/event_config.json` 的当天起点已统一到 `hall_entrances.doors`（11 个新门位 `E1a`…`W2b`），顶层 `entrances` / `default_entries` 名单已移除；`hall_entrances.default_entries` 给出每日默认（`E1a`/`E1a`/`E7a`），`legacy_entries` 提供 7 个旧 ID 到新门位的迁移映射。`hall_entrances` 按届次提供 `e123`、`e7`、`w12` 的门位，验票提示不授予通行权限；门位按 `direction` 区分入口（`in`/`both`）与出口（`out`/`both`），均须 `status=verified`、日期、时段、文本字段、唯一 ID 和路网挂接全部满足。Web 读取 `/api/config` 和 `/api/nav-graph`，Android 使用打包的同届配置与路网。`backend/hall_entrances.py` 与 `static/core/router.js` 同构提供 `day_start_doors`、`normalize_entry_id`、`default_entry_id`、`resolve_day_entry`，`plan_route`、`read_route`、离线 `route_plan.js` 和 Markdown/PDF 导出共用；保存的旧起点在读取时自动迁移并回写。缺少匹配的分馆规则的其他届次沿用原有路由格式。

`backend/hall_entrances.py` 与 `static/core/hall_entrances.js` 同构实现门位筛选、校验和馆内首尾段计算；`backend/router.py` 和 `static/core/router.js` 先校验门 ID 唯一性、馆别、方向、状态、证据、日期、坐标与路网挂接，再按预计到门或离摊时间检查左闭右开的开放时段。时间未知时只接受覆盖全天的时段。有首摊或末摊时还要验证可走路径。状态允许 `verified` 与 `unverified`；未核实门允许手选（界面和导出标「未核实」），自动排序仍将已核实门置前；只有关闭、方向不符、不可达或非法状态返回 400。C109 的 11 个门位已对照 Big Sight 官方总图和 C109 会场图标记为 `verified`、`direction: both`、`days: [1,2,3]`、`windows: [[0,330]]`，东1–3 上沿外墙卷帘门不加入。

**路线计算**　首站和跨图到访以届次、日期、来向图、目标图及首摊 ID 标识。再次进入同图可另选门，同图续站不重复计费。优先采用有效的本次选择，其次使用同图当天起点，再按来向或首摊所在厅、可走距离和门 ID 排序。GPS 在首摊同图时可临时接管起步位置。

- `zone_transfers` 估算到目标馆门口，峰时修正只计一次。M13 从门内 `ax/ay` 到首摊挂接点寻路并逐段检查碰撞，`x/y` 用于地图标记。评分和最终时间轴共用分段成本，馆内按到门时的速度计时，排队另计。
- 已在馆内时从指定时间和可走点出发，换馆成本为零。无有效起点时保留目标和已知成本，首段及受影响的时间待定，不跨图直连。Markdown 和 PDF 分列换馆与首段，PDF 只在相应分图标记已知起点。

**交互与会话**　`static/core/hall_entrances.js` 管理分馆面板、SVG 入口圆标和出口方标、预览。无当前目标时从 `availableEntrances` / `availableExits` 取门，有目标时入口使用该次 `arrival.candidates`，出口使用该次末摊 `departure.candidates`；无可用出口显示「本馆暂无已核实出口」，不伪造路线。门标与路线开关分开，预览只显示一条虚线。确认后按日保留到访入口、出口选择及站序。**登录后**经 `provider.loadVenueChoices` / `saveVenueChoices` 存到服务端 `user_settings.venue_choices`（按 `user_id` + `event_code` 分组，`GET` / `POST /api/venue/choices`），换设备可读回；远端为空而本地有选择时自动上推。水合用竞态令牌，写入用串行 Promise 链（`flushChoices()` 暴露给测试）。**未登录**仍只写浏览器本地存储 `comiket:hall-visits:v1:<event>:anonymous`，离线 Provider 使用 `venue_choices:<event>` 元数据键。刷新或切换日期后回读并重新校验；失效项丢弃并提示，用户或届次变化时清空。预览和刷新分别校验请求序号与上下文，选点要与 M15 加摊、M20 草稿和 M21 改位互斥；M20 确认后重新套用有效入口/出口选择。

**数据边界**　`static/core/data_provider.js` 将 Web 临时选择放入 [POST 请求体](../api.md#分馆入口出口与馆内首尾段)，Android 从 SQLite 读取清单并在本地计算；PDF 导出改由 POST 传递同一份选择。Web 断网重算依赖已加载的路网和权重。自选位置不写入清单、动线偏好或云同步数据，也不进入 URL 或日志。动线确认仍由 M20 负责。当前 Web 临时重算、权重预览和带分日选择的导出直接调用 `plan_route`，与 M20 的 `read_route`、`export_routes` 分开，尚需验证确认版票种、站序和锁能否完整保留。

## 4. M20 第 4 期 · 单向/封路通行规则（有向图）

**配置**　`data/event_config.json` 的 `passage_rules` 与 `hall_entrances` 平级，含 `event_code` 与 `rules[]`；每条规则带 `id`、`map_id`、`kind`（`one_way` / `closed`）、`from` / `to` 坐标、可选 `days` / `windows` / `status` / `evidence`。C109 尚无有据可查的单向/封路资料，配置留 `rules: []`，行为与未配置时完全一致；不新增虚构规则。规则编辑入口归 editor scope，本模块只读取与展示。

**双端同构**　`backend/router.py` 与 `static/core/router.js` 一一对应实现 `active_passage_rules` / `activePassageRules`、`_filtered_base_adj`、`_has_passage_rules`、`_rule_window_active` / `_ruleWindowActive`、`_match_rule_edge` / `_matchRuleEdge`：按届次、地图、状态、日期、时段、规则 ID 去重及坐标容差 0.75 匹配 M13 nav 边，生成有向邻接表（`one_way` 禁反向，`closed` 双向禁行）。启用规则时禁用「同 corridor edge 直连」快捷路径与 `_build_distance_cache` 的预计算距离，所有距离由 Dijkstra 实时计算。`plan_route` 把 `effective_day` 与已知 `cur_min`（未知传 `null`）沿 `find_corridor_path` → `travel_cost` → strict mesh 分支透传，保证评分、时间轴与 `corridor_pts` 一致；Markdown/PDF 直接复用 `route["steps"]`，因此导出自动遵守规则。`static/core/coords.js` 的 `pyRound` 在 `ndigits=0` 时按精确二进制平局判断，避免 Python/JS 总步行分钟数差 1。

**只读展示**　`static/core/hall_entrances.js` 的 `passageInfo()` 在分馆面板追加 `<details class="hall-rules">`（样式在 `static/hall_entrances.css`），列出规则条数、类型、地图、日期、时段、状态与依据并注明「只读、编辑入口归动线编辑器」；动态文本一律经 `escapeHtml`。不提供任何写入接口或编辑控件。

## M28 浏览器启动

服务端按静态内容签发 X-Cmk-Build，HTML 引用同代 JS/CSS。SW 仅处理静态白名单，完整安装后写 ready 标记；缓存读取上限 1.1 秒，同代网络补读上限 4 秒。首次未受控导航须结合浏览器 Navigation Timing 和入口日志诊断。core/pwa_startup.js 对配置、身份、清单、动线 GET 执行 8+7 秒预算。离线身份仅供本地视图，恢复在线先验证账号。

## 个人表格绑定

`backend/sync_settings.py` 在 SQLite 初始化时仅保留有本人授权标记的表格目标，不更改规划偏好或摊位。`backend/cloud_sync.py` 使用本人 `drive.file` 授权访问表格，数据库快照独立运行。切换表格时自动推送默认关闭。

## M32 · C109 室内图

合册页 1–4 → fetch_maps.py 去位图 SVG / build_booth_cells.py 格表 → event_config.maps → 标签、总览、录入与清单。SVG 1031.81 × 728.504，百分比独立于显示画布。旧格复用几何一致的校准 aisle_xy；南馆 57 个岛段按 M23 分席。南馆导航与离线资源由 M33/M36 接入。
