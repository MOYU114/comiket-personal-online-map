# 路线规划、编辑与导航

> 本文是 [架构总览](./README.md) 的分篇。新增或改动本领域的模块时，在这里补一段：写清模块文件、数据流，以及 Web 和离线端分别怎么做。

当天站序的计算、编辑、确认、计时与导出，以及会场内的定位和实时建议。默认只展示用户自己确认过的路线，见 [宪章](../constitution.md) 第 2 条。

## 路网与寻路
- **M13（官方通道导航图与零穿墙路径规划）**：由 `scripts/build_nav_graph.py` 结合 `data/booth_cells_C109.json` 与 `data/nav_obstacles_C109.json` 生成 `data/nav_graph_C109.json`（并由 `scripts/verify_nav_graph.py` 生成叠图自检），`backend/router.py` 与 `static/core/router.js` 同构执行朝向感知无碰撞边挂载与 Dijkstra 寻路，并经 `GET /api/nav-graph` 与 `scripts/sync_mobile_assets.py` 同步至 Web 与 Android 离线端。
- **M26（岛间过道与吸附修复）**：`scripts/build_nav_graph.py` 只用 `data/booth_cells_C109.json` 的真实摊位格聚合岛障碍，不再用渲染用的灰色分隔带生成障碍；补齐岛间中心线，并用 `--sync-aisles` 把每格的 `aisle_xy` 写回格表。终点接入按 `facing_aisle` 与 `aisle_xy`，半格按 M23 方向保持同侧。单次最短规划内按有向对象和精确到达状态复用路段代价，对接入投影按距离下界剪枝。
- **M33（C109 四图双向路网）**：`scripts/build_nav_graph.py --verify` 以 M32 的官方格表、审图主道和摊面吸附坐标为输入，在交点分割通道，输出 `data/nav_graph_C109.json`（schema 2）。`graph_version` 取地图内容摘要。西馆上部隔墙不连通，只经中庭 A–B、C–D、A–C、B–D 四条双向道路换馆，各交点可转弯。南馆缺少比例尺，按约 1.8 米摊宽及页面纵横比**估算，待标定**。
  - Web 从 `GET /api/nav-graph` 获取图，离线端读打包副本。`backend/router.py` 与 `static/core/router.js` 逐图校验就绪状态，吸附时校验投影与障碍；跨图分段，无可达通道时报错。馆内通道和固定场馆出入口是两套规则，后者的产品去留见 [场馆分篇](./venue-entrances.md)。
  - M32 正式格表共 5601 格。四图按顺序有 190、84、146、80 个路口及 331、143、248、136 条双向边。每图均为一个连通分量。南馆缺图时沿用 M32 的局部告警，不能借用别馆的几何。构建时检查每条边与摊格、实体隔墙及禁行区的碰撞。西馆两横位于 y=51.5 和 80.9，两纵位于 x=39.1 和 61.6。
- **M38（双端规划提速）**。Python 与 JS 的 router 在单次主动规划内缓存有向路段。shortest 对当前顺序建立正反两个方向的累计里程下界，先判断一次反转能否节省超过 1 米，再仿真候选。smart 和 strict 保留多起点搜索，记录每轮当前路线的累计分数、出发时间、时间可信度和已访馆集合。从移动或反转的首个变化站继续计分，候选已无可能取得 0.05 以上的改进时停止。距离、时段和排队规则不变，最终仍完整仿真选中的路线。
  - 同馆存在限行规则时禁用静态距离缓存，跨馆有特殊时窗时按精确时刻计算。无特殊时窗时，跨馆代价复用仍区分方向、目标站、时间是否已知、转场高峰、抵达步速与闭馆边界。每次调用独立缓存。超过 100 站时跳过反转下界矩阵，继续精确仿真。
  - 用 M13 固定种子的 40 摊跨馆样本和 M38 的 42 摊东馆样本计时，从调用 plan_route 或 planRoute 开始，包含最终时间轴和折线，不含网络或界面渲染。两个运行时逐字段核对整份 JSON。测试记录见 M38 的 testing.md。
- **性能底线**：40 个摊位的最短规划须在 500 ms 内完成（`tests/test_nav_mesh_routing.py`）。

## 规划与权重
- **M16（热度设置）**：`backend/router.py` 与 `static/core/router.js` 在单个用户的清单内按天计算缺失项的估算值，样本不足时扩大到该用户全部天数。服务端从 `user_settings.planner_weights` 读取参数，离线端从本地 SQLite 读取。预览只计算路线，保存后调序和导出共用设置。手动分与档位随清单同步，个人权重不写入共享表格。

## 动线编辑与确认
- **M20（动线编辑，第 1～3 期）**：`static/core/route_editor.js` 管理可撤销的内存草稿、请求序号、手绘路径与显示偏移，`static/core/route_editor_ui.js` 连接全屏编辑弹窗、动线列表、地图卡片、切日保护与全局偏好；`static/core/manual_route_editor.js` 负责 M13 导航图泳道合并、吸附、按路网最短路拼接途经点、按路口切分的过道段区块假名与隔断计算，`static/core/route_editor_map.js` 负责弹窗地图的泳道分线、摊位格叠加、区块假名和途经点拖动，`static/route_editor.css` 承载编辑弹窗与叠加样式。地图和动线列表可以显示 `ui.routeDraft`，GPS、回放、导出和同步不消费草稿。M5 临时建议不能拆锁，M16 保存权重不重排确认版。手绘 `manual_paths` 与途经点在 Web 与离线 Provider 同构校验（服务端按 `waypoints` 用 M13 路网重新生成 `pts`、拒绝穿格、重算绕行里程/时间，读取已存方案时逐段容错丢弃失效段并在成员关系变更时清理）；馆间转场和局部通行规则由双端 router 计算，末站不再生成离场段。
  - `backend/route_plan.py` 与 `static/core/route_plan.js` 重建当天目标、核对版本及有向锁，站点由 ID 指定。M13 寻路器提供接入边、经过顶点、原始路径及展示折线；重新计算与已存走法不一致时标为失效而非静默覆盖。`backend/route_groups.py` 与 `static/core/route_groups.js` 以未选站、已买站、部分命中链为边界，把完整链作为整体比较，复用热度成本与路网距离缓存并重新仿真时间线。
  - Web 的 `route_plans(user_id,event,day)` 和独立 `route_preferences(user_id)` 与 `booths.route_order` 在同一 SQLite 事务更新。离线的展位和动线共用 `static/core/data_provider.js` 的连接与按库串行的写队列，由 `static/core/route_native.js` 在 Capacitor 下接入本地清单与打包路网。`sync_meta` 按届次/日期存计划，独立键保存全局偏好，在同一事务内复核、确认和推进同步版本。旧表不承载完整方案；外部清单覆盖后按已确认 ID 顺序投影，新站追加，缺失的锁端点等待显式解锁。
  - M21 与 M20 使用相同的届次边界和记录版本。未归属记录不参与当日动线；调整站序时刷新记录版本，移动展位时核对锁定端点。页面在编辑动线与选图改位之间互斥，按日期和请求序号丢弃迟到的预览。
- **M22（清单合并与插队排序）**：`static/core/route_editor_list.js` 把「参展清单 & 优先级同步表」与「顺序 + 勾选已买表」合为 `#listContainer` 中的一张表，并以 `routeEditor.visible().steps` 为唯一站序真值（列表顺序即优先级顺序）。其纯函数 `destinations()` / `resolvePosition()` / `apply()` 复用 `static/core/route_groups.js` 枚举「移到第 N 位」目的地，供表格数字输入、表格下拉与地图弹窗 `#popMoveTo` 共用；改序统一走 `route_editor_ui.js` → `route_editor.js` 的 M20 草稿预览与确认，不直接写库。跨天行不参与插队，已买站与锁链沿用 M20 保护规则。样式在 `static/route_editor.css`，`static/app.js` / `index.html` / `mobile.js` 仅接线；`scripts/sync_mobile_assets.py` 按既有规则把新模块与 CSS 同步到 Android 离线端。
- **M29（途经点与停留）**：沿用 M20 的 `manual_paths`、预览与原子确认。每段以有向相邻站对为键，保存隐藏走法点 `controls`（带 `slot`）和显式途经点 `visits`（名称、备注、`stay_mins`），旧 `waypoints` 视为 `slot=0` 的走法。`backend/route_plan.py` 与 `static/core/route_plan.js` 按槽逐段在路网上重新寻路并重建 `pts`，不信任客户端折线。确认后的走法和停留在站序确定后注入 `router` 的时间模拟：步行按该段实际出发时刻，停留只计入到达和总时长，后续排队、跨馆和预警复用同一时间轴。界面在 `route_editor_ui.js` / `route_editor_map.js`，拖线、选点与表单互斥。

## M34 自选起终点与 M39 默认首末摊

`backend/route_plan.py` 的 `_plan` 与 `static/core/route_plan.js` 的 `planEndpoints` 共用一套顺序处理。先按账号和日期校验显式端点。摊位端点使用清单内的坐标，通道端点吸附到同图可达泳道。没有显式起点时从首个待逛摊位开始，首段为零，仍计排队时间。空日可编辑，单个通道点计零米，两个通道点之间按路网行走。已购或失效的摊位端点退回自动并提示。

全天只仿真一次，沿用 M29 手绘路径、停留与实际出发时刻的通行规则。M35 `plan_day` / `planDay` 从最终站序按连续地图分段，保留回馆。跨图只计转场，不生成连线。同图自选通道终点使用 `segments[].exit_pts`，有有效摊位时也写入相应末站以供导出。读写方案沿用 Web 的 `route_plans` 与离线 SQLite 的 `sync_meta`，按账号、届次、日期隔离。

## 通行规则（M20 第 4 期）
**配置**　`data/event_config.json` 的 `passage_rules`，含 `event_code` 与 `rules[]`；每条规则带 `id`、`map_id`、`kind`（`one_way` / `closed`）、`from` / `to` 坐标、可选 `days` / `windows` / `status` / `evidence`。C109 尚无有据可查的单向/封路资料，配置留 `rules: []`，行为与未配置时完全一致；不新增虚构规则。规则编辑入口归 editor scope，本模块只读取与展示。

**双端同构**　`backend/router.py` 与 `static/core/router.js` 一一对应实现 `active_passage_rules` / `activePassageRules`、`_filtered_base_adj`、`_has_passage_rules`、`_rule_window_active` / `_ruleWindowActive`、`_match_rule_edge` / `_matchRuleEdge`：按届次、地图、状态、日期、时段、规则 ID 去重及坐标容差 0.75 匹配 M13 nav 边，生成有向邻接表（`one_way` 禁反向，`closed` 双向禁行）。启用规则时禁用「同 corridor edge 直连」快捷路径与 `_build_distance_cache` 的预计算距离，所有距离由 Dijkstra 实时计算。`plan_route` 把 `effective_day` 与已知 `cur_min`（未知传 `null`）沿 `find_corridor_path` → `travel_cost` → strict mesh 分支透传，保证评分、时间轴与 `corridor_pts` 一致；Markdown/PDF 直接复用 `route["steps"]`，因此导出自动遵守规则。`static/core/coords.js` 的 `pyRound` 在 `ndigits=0` 时按精确二进制平局判断，避免 Python/JS 总步行分钟数差 1。

**M39**　移除固定门面板，通行规则仍由两端路网执行，手动走法继续按相邻摊位保存。

## 导出
- **M11（高清矢量路线图 PDF 导出）**：`backend/pdf_exporter.py` 基于 PyMuPDF（`fitz`）与 `backend/cell_geometry.py`、`backend/router.py` 直接在官方底图 PDF 上叠加半格色块、编号徽标与路线折线，无需无头浏览器即可导出可打印的 Web Catalog 风格矢量 PDF。

## 会场导航
- **M4（GPS 定位与保底路线跟随）**：基于 M2 的地图坐标空间与 M3 的 Android 定位能力，提供自由开关、Big Sight 坐标校准与蓝点跟随（不破坏既有路线）。
  - `static/core/geo_calibration.js`：由不少于 4 组经纬度与地图坐标控制点求单应矩阵，把 GPS 位置和精度换算到底图坐标，并吸附到通道。
- **M5（实时动态路径重算）**：建立在 M4 实时位置与现有热度/时间路由模型之上，以实验性双模式开关形式提供非破坏性重算建议。
  - 实现在 `static/core/realtime_reroute.js`，默认静态路线，实验模式需用户开启，建议不覆盖已确认路线。

## M37 用户站序优先

显式预览：`backend/route_groups.py` 与 `static/core/route_groups.js` 先从已确认顺序中排除已买、显式端点和部分命中锁链，完整链作为不可拆块。非连续选区按原槽位回填，未选站保留并参与行走与排队计时。无锁全日直接走策略规划，不做第二轮全量插入；局部候选向前/后最多插入 3 个块，超过 3 秒返回可见错误。`heat` 仅按分数、等级、同图临近与稳定 ID 决胜，不搜索；`smart` 综合排队热度和步行，`strict` 优先等级，`shortest` 优先距离。`tests/test_m37_confirm_order.py` 驱动 SQLite 与 Node 对照 42 站和 14 个分散槽位的真实预览、确认及重开。
`backend/db.py` 按添加顺序读取；`backend/route_plan.py` 在本人、届次、日期内补齐 `route_plans`，首次按正 route_order 优先，同序按添加先后排列。无已存顺序时保存未确认的成员快照，便于新增后提示顺路插入，不会阻止旧客户端手排。无变化不重写。`backend/server.py` 的常规 GET 和 POST 共用读取，忽略旧门参数。`static/core/route_plan.js` 在本地计划上投影，`static/core/route_editor.js` 和 `static/core/route_editor_ui.js` 发送显式策略或 insert_id 预览，复用确认版本。局部插入比较同图可走边增量，跳过锁、手绘和已买保护位置，不写结果表。

`route_plan.py` / `route_plan.js` 向 `route_groups.generator` 第五参传校验后的 `{start,end}`（自动为 null），先确定显式端点，再按生成结果拼段，不在生成后移动站点。`route_editor_list.js` 标记无手动分、档位和社交数值的估算热度。`route_editor.js` 只为预览创建 AbortController，经 `data_provider.js` 传入 Web 请求或离线队列；3 秒后显示耗时，15 秒到期或取消时中止等待、作废序号，草稿保持不变。离线同步计算期间不能抢占主线程，返回时复查时限。确认只提交预览后的站序，核对返回顺序再刷新。
