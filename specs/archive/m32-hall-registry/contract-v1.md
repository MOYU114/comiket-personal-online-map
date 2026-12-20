# C109 现场接口 v1 · A–F 联调约定

冻结基线 f7396a5；以该版 main 的 M26/28/29/30 为准，不引入 M30 分支额外提交。样例为合成坐标，不可用于生产导航。此文档随 M32 一起评审，其余分支只读参考，无运行时依赖。字段为 JSON，JS/Python 同义。

## 所有权和交付顺序

- A M31 offline：启动、恢复失败容错和可重试的就绪提示。独占 pwa_startup.js、startup_guard.js、sw.js 启动与缓存策略、app.js 启动接线、index.html 启动区。独立提审，不等其他功能，不要求旧图具备新字段。
- B M32 venue：event_config.json、booth_cells_C109.json、static/maps、坐标/摊格生成、地图注册与显示；backend/config.py 地图接线、app.js 地图枚举。不得改路网。
- C M33 venue：nav_graph、nav_obstacles、路网构建验证、双端 router、hall_graph*。独占路网载入与寻路。消费 B 的摊格，B 未就绪先按样例测试；正式数据须以 B 实测产物复验。禁先行发布临时路网。
- D M34 editor：起终点选择与规划、双端 route_plan、manual_route_editor、route_editor*、route_editor.css；app.js 规划和编辑、index.html 端点控件、server.py 规划参数接线。调用 C，不改 router；保留 M29。E 接口从此处调用，模块未提供时同图照常可用，跨图需明确提示。
- E M35 editor：双端 route_groups、route_explore_day*、按天分段与转场；app.js 当日行程展示、index.html 行程区域；提供 planDay/plan_day 纯分段函数，D 负责在规划器中调用。不得改 route_plan 和 router。
- F M36 offline：idb_*、data_provider、sync_mobile_assets、sw.js 仅资源清单、app.js 仅草稿恢复接线。B/C/D/E 独立自测可用合成 fixture，不引用他分支私有文件；F 负责最终离线资源复核。

每人限自己的 worktree 和上述接线段，各公共文件累计增删 ≤120 行/单。只在各自分支追加本模块 specs/README.md 行、架构/API 小节、专属测试和必要脚本标签；其他共享改动先报 Coordinator。先提交四件套及索引再写实现。不要合并其他分支；必要依赖交 Coordinator 决定并写评审单。先 A，B→C，E 与 D 并行契约测试，D/E 联调后 F 复验。每人先推本分支并回报 spec/实现/最新 SHA、文件、实测、前置、风险、scope_exempt。Coordinator 独占集成与提审，在各自分支完成测试记账和 check-submit。正式硬依赖必须在基线可用才算完成。

## 地图与寻路

配置沿用 event_code=C109、maps 字典，按 e123/e7/w12/s12 固定顺序展示，id=键，image=/maps/<id>.svg，width/height 为实际底图尺寸。正式底图仅 C109Map_all_B4.pdf 页 1–4，标注版仅参考。坐标原点左上，x/y 有限数百分比 [0,100]，不同图不共享坐标系。hall、map_id 不混用；西1/西2同属 w12。M30 区域按原图坐标保留。

```json
{"event":"C109","schema_version":2,"graph_version":"fixture-1","maps":{"e7":{"scale_x":2,"scale_y":2,"nodes":[[10,10],[15,10]],"edges":[[0,1,10,1]],"directed":false}}}
```

为单图节选。图结构保留旧 obstacles、wall_obstacles、blocked_zones、walkable_bounds 等，边仍为 [起节点下标,终节点下标,米,代价系数]，只存一次，双向展开；graph_version 为每次几何/拓扑改变都更新的非空版本串。禁止穿墙、穿摊、跨图直线或无路时穿越回退。西馆 R3 仅中庭 A-B/C-D/A-C/B-D，四点可转，禁上部直穿及中间纵线。漏画不代表断路，其他图改向先交差异等主管确认。

就绪对象 `{state:"loading"|"ready"|"error"|"stale",map_id,graph_version:null|string,reason:null|string}`。C 提供 router.graphStatus(nav,mapId,expectedVersion) / graph_status；无数据 loading，显式加载失败由调用方置 error，损坏或缺图 error，版本不匹配 stale；仅结构和边有效才 ready。旧图无版本仅在未要求指定版本时兼容并返回 null。A 启动可用性不等待图，图未就绪禁相关规划并可重试，不能阻止浏览、离线恢复或让其他图失效。D 用 router.snapLanePoint(nav,mapId,x,y) / snap_lane_point 返回 `{map_id,x,y}` 或 null，沿用 M26 最近合法泳道并检查障碍。

## 行程和草稿

```json
{"draft_version":2,"event_code":"C109","day":1,"graph_version":"fixture-1","start":{"kind":"booth","map_id":"e123","booth_id":11},"end":{"kind":"lane","map_id":"e7","x":15,"y":10},"ordered_ids":[11,12,13],"manual_paths":[{"map_id":"e123","pair":[11,12],"controls":[],"visits":[]}],"segments":[{"map_id":"e123","ordered_ids":[11,12]},{"map_id":"e7","ordered_ids":[13]}],"transfers":[{"from_map_id":"e123","to_map_id":"e7","after_index":0,"duration_sec":null}]}
```

start/end 独立可为两种类型；booth_id 是当天可访问的具体摊位记录 ID（沿用 ordered_ids 类型），按数据源解析位置与图，不信任客户端附加坐标；lane 先吸附验证，拒绝非法点。缺省取首末实际站，不注入固定出入口。摊位端点固定首尾且不重复消费；同点、空列表、只有自定义点均须明确定义。旧 entry 仅作旧请求兼容。M29 manual_paths 以相邻同图 pair 为键，保留 controls 的 slot 和 visits 原有停留计时语义；旧 waypoints 走原迁移，pts 只作派生，路径失效列入 invalid_manual_paths 并提示。

E：planDay({day,start,end,ordered_ids},targets,config) / plan_day 同参，targets 为当天摊位对象数组，输出 {day,segments,transfers}。按相邻同图连续段切分，允许回馆、端点独占空段，after_index 为前段零基序号；跨图仅转场提示，按配置折秒，未知 null 且提示，不伪造 0 或画跨图连线。D 调用后按段路由，首末段套端点，其他段按首末站，时间累计含明确停留与已知转场。

F：草稿外层 draft_version 独立于 M29 乐观锁 version，按账号/活动/天隔离；保留原有附加字段及区域标注。旧草稿缺 start/end 取 null，恢复后由 D 解析；graph_version 变化或未知不复用旧几何，保留意图提示重新规划，未来版只读保留、禁覆盖。切号/离线/重试不串写。所有分支严格保留 40 摊 500ms 门槛。
