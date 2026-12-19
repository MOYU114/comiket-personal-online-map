# M13 详细设计文档：官方通道导航图与零穿墙路径规划（Corridor Nav-Mesh）

## 1. 总体架构

```text
data/booth_cells_C109.json (4,701 exact cells)
          +
data/nav_obstacles_C109.json (hall outer bounds, inter-hall divider walls + doorways, service zones)
          │
          ▼  scripts/build_nav_graph.py (离线一键构图 + 连通性/碰撞校验)
data/nav_graph_C109.json (节点 / 无碰撞过道边 / 简化障碍集 / 门洞元数据)
          │
    ┌─────┴─────────────────────────────┐
    ▼                                   ▼
backend/router.py                 static/core/router.js
  · load_nav_graph(event_code)      · load via /api/nav-graph (or offline cache)
  · attach_to_nav_graph()           · attachToNavGraph() (数值与 tie-break 完全同构)
  · find_corridor_path()            · findCorridorPath()
    │                                   │
    ▼                                   ▼
M9 路线样式与回放 · M11 PDF 导出路线图 · M3 Android 离线版
```

## 2. 障碍模型设计（`data/nav_obstacles_C109.json` + 自动聚合）

### 2.1 摊位岛块障碍（自动从 `booth_cells_C109.json` 生成）
- 将每个摊位格矩形 `(x0, y0, x1, y1)`（百分比坐标 `0..100`）按同 `map_id` + 空间邻接（间距 < 0.35%）聚合成**岛块多边形/轴对齐矩形（AABB）**；
- `e7` 右下角斜壁（`dir == "diag"`）若含四边形顶点或由紧密斜排矩形构成，按有向包围盒（OBB）或逐格矩形保留碰撞体，避免用过大的轴对齐外接框误封斜向过道；
- 碰撞判定时对每个障碍矩形施加微小安全内缩/外扩语义区分：
  - **构图建边时**：障碍向外膨胀 `pad_edge = 0.12`（确保过道中心线与摊位边留出清晰视觉间距，不擦边）；
  - **路径零穿墙校验时**：障碍向内微缩 `eps_check = 0.05`（允许路径端点精准停在摊位正面边缘上，但严禁进入任何摊位格内部）。

### 2.2 场馆物理隔墙、外边界与不可通行区（显式声明 + PDF 核对）
新增轻量静态配置文件 `data/nav_obstacles_C109.json`（每馆仅十几条几何记录，便于人工对照官方 B4 PDF 精准核对与换届维护），包含三类几何：
1. **`walkable_bounds`**：每张底图内允许步行的有效场馆外框多边形（防止路线绕到地图空白边距或场馆外墙之外）。
2. **`walls`（实体隔墙线段/矩形）**：
   - `e123`：东 1↔东 2、东 2↔东 3 之间的实体隔墙，按官方 PDF 真实大通道口（北侧/中部/南侧宽门洞）分段挖空，未挖空处严禁穿透；
   - `w12`：西 1↔西 2 中间隔墙与西中庭（Atrium）上下层不可直接跨越区，仅在官方平面联络通道处留开口；
   - `e7`：东 7 右下斜壁外侧与入口侧墙体。
3. **`blocked_zones`（不可通行设施矩形）**：
   - 地区本部、救护室（First-Aid）、画材贩卖、社团窗口、洗手间块、大型结构柱体等，确保路线不会从服务区柜台中间穿过。

## 3. 自动化通道构图算法（`scripts/build_nav_graph.py`）

### 3.1 候选过道线提取（覆盖三张底图全部区域）
对每张地图 `map_id in ("e123", "e7", "w12")`：
1. **轴向通道中心线**：
   - 收集该馆所有岛块 AABB 的左右边界与上下边界，按 X / Y 排序；
   - 对每对相邻岛块之间的空白间隙（宽度 `>= 0.45`），取间隙中点生成一条候选垂直过道线 `x_mid` 或水平过道线 `y_mid`；
   - 合并间距 `< 0.25` 的近似重复中心线，自动覆盖 `e123` 全部列间过道、`w12` 上下半区（含此前完全缺失的 `y=50.5..93.0`）以及四周壁摊前环道。
2. **斜向通道补充（`e7` 斜壁专项）**：
   - 针对 `e7` 右下斜壁 `A-01..A-18`，沿斜壁内侧法向偏移约 `1.2%` 生成一条平行斜向过道折线，并与相邻纵横过道线求交入图。
3. **入口锚点与门洞中点注入**：
   - 将 `event_config.json` 中本馆所有 `entrances` 的合法站立点，以及所有 `walls` 门洞开口中点强制加入候选节点集，确保入口和跨厅门洞必在图上。

### 3.2 网格建边与碰撞裁剪
1. 将所有候选过道线的交点 + 门洞点 + 入口点去重（阈值 `0.12`）作为图节点 `nodes`。
2. 沿每条候选过道线将落在线上的节点排序，仅在相邻两点 `(u, v)` 之间尝试连边：
   - 校验线段 `(u, v)` 完全位于 `walkable_bounds` 内；
   - 校验线段 `(u, v)` **不与任何膨胀后的岛块障碍、`walls` 或 `blocked_zones` 相交**；
   - 通过则加入无向边 `(u, v, meters)`，其中 `meters = hypot((x1-x0)*scale_x, (y1-y0)*scale_y)`。
3. **冗余清理与连通性自检**：
   - 移除度为 0 的孤立节点与无摊位挂载的悬空死胡同毛刺（保留所有入口与摊位可达边）；
   - 执行 BFS 校验主连通分量覆盖所有预设入口与全部官方摊位；若存在断链，构建脚本直接以非零退出码报错并打印断链坐标（阻止产出残缺导航图）。

## 4. `data/nav_graph_C109.json` 数据结构

```json
{
  "event": "C109",
  "schema_version": 1,
  "generated_from": {
    "booth_cells": "data/booth_cells_C109.json",
    "obstacles": "data/nav_obstacles_C109.json"
  },
  "maps": {
    "e123": {
      "scale_x": 2.93,
      "scale_y": 1.91,
      "nodes": [[x0, y0], [x1, y1]],
      "edges": [[u, v, meters, weight_mult]],
      "obstacles": [[x0, y0, x1, y1]]
    }
  }
}
```
- 体积估算：三馆合计节点 ~1,200–2,000、边 ~2,200–3,800，压缩前 JSON 约 120–220 KB（远小于 `booth_cells_C109.json` 的 1.2 MB），适合直接随静态资源与离线包分发。
- 同时可把每个摊位在构建期预计算的合法正对过道投影信息（可选或在运行时 O(E_local) 计算）缓存，保证单次寻路 < 15ms。

## 5. 摊位朝向挂载与寻路改造（`backend/router.py` & `static/core/router.js`）

### 5.1 摊位正面边缘接入点（`booth_face_point`）
- 给定摊位 `pt`（含 `x, y`、以及 M8 返回的 `cell_bbox = [x0, y0, x1, y1]`、`facing_aisle`）：
  - `facing_aisle == "left"` → 正面点为 `(x0, y)`，法向朝 `(-1, 0)`；
  - `facing_aisle == "right"` → 正面点为 `(x1, y)`，法向朝 `(+1, 0)`；
  - `facing_aisle == "up"` → 正面点为 `(x, y0)`，法向朝 `(0, -1)`；
  - `facing_aisle == "down"` → 正面点为 `(x, y1)`，法向朝 `(0, +1)`；
  - `facing_aisle == "diag"` → 沿单元格内侧法向取朝向通道的边中点；
  - 无 `cell_bbox`（降级估算点）→ 退化使用 `(x, y)`。

### 5.2 无碰撞动态边挂载（`attach_point_to_nav_graph`）
1. 在 `nav_graph[map_id]` 的合法边集合中，寻找距离 `face_pt` 最近且满足以下两个条件的投影点 `proj`：
   - **朝向一致**：向量 `proj - face_pt` 与 `facing_aisle` 法向点积 `>= 0`（绝不挂到岛块背面过道）；
   - **无碰撞连线**：接入短线段 `(face_pt -> proj)` 不与任何其他摊位障碍矩形或隔墙相交。
2. 将 `proj` 作为临时节点动态拆分它所在的无向边 `(u, v)` 为 `(u, proj)` 与 `(proj, v)`，并接入 Dijkstra 图。
3. **废除盲目 `same-aisle shortcut`**：仅当起点与终点投影在同一条过道边上（或两点直连线段严格通过无碰撞检验）时，才直接相连，否则严格走图内最短路径。
4. **首尾路径点规范**：返回 `pts` 为 `[face_start, proj_start, ...graph_nodes..., proj_end, face_end]` 并合并距离 `< 0.08` 的重合点与共线中间点，视觉上精准从起点摊位正面走出过道，沿通道拐弯，最终停在终点摊位正面边缘——既清晰对应 M12 半格高亮，又完全不穿摊位背面。

### 5.3 距离估算一致性与 `travel_cost` 同步
- `travel_cost()` 在同馆内进行 Or-opt / 2-opt 排序优化时，使用 `find_corridor_path()` 的缓存距离（按 `(start_key, end_key)` 记忆化），避免把“隔着实体墙但直线很近”的两个摊位误判为紧邻，从而进一步消除不合理的来回折返。
- 当 `nav_graph_<EVENT>.json` 不存在时，平滑回退至旧 `corridor_grids` 逻辑。

### 5.4 双端同构与离线支持
- 新增只读端点 `GET /api/nav-graph`（按当前 `event_code` 返回 `data/nav_graph_<EVENT>.json`，支持 ETag / 缓存，公开可读或随静态配置加载，遵守现有鉴权策略）；
- `static/core/router.js` 接受 `navGraph` 参数（或挂载在 `config.nav_graph`），实现与 `backend/router.py` 完全一致的 `pointToSegmentProj`、`segmentIntersectsRect`、`attachToNavGraph` 和 MinHeap Dijkstra（含一致的浮点四舍五入与 tie-breaking）；
- M3 离线缓存清单（Service Worker / `data_provider.js`）纳入 `nav_graph_C109.json`。

## 6. 边界情况与风险控制
| 风险点 | 缓解措施 |
| :--- | :--- |
| 隔墙门洞坐标与官方 PDF 偏差 1–2% | 提供 `scripts/verify_nav_graph.py` 将导航图边集与障碍框半透明叠加到 `e123.svg` / `e7.svg` / `w12.svg`（或 B4 PDF PNG）输出肉眼核对图 |
| `e7` 斜壁附近网格过密或漏连 | 在构图脚本中对 `e7` 斜向过道做专门的端点交接测试与单测断言 |
| Or-opt 迭代频繁调用图寻路变慢 | 同一次 `plan_route()` 内对所有选中摊位做一次 pairwise 距离矩阵预计算（N ≤ 80 时只需跑 ≤ 80 次单源 Dijkstra，总计 < 30ms） |
| 某些角落摊位朝向标注有微小误差导致法向过滤无解 | 挂载函数采用两级搜索：先严格按 `facing_aisle` 半平面 + 无碰撞找最近边；若无解再放宽朝向半平面但仍**强制要求无碰撞**，绝不退化到穿墙直连 |
| 前端旧数据缺少 `cell_bbox` / `facing_aisle` | `coords.py` / `coords.js` 在查表解析时已透传 `cell_bbox` 与 `facing_aisle`；若遇到未命中估算点（`exact: False`），仅使用无碰撞最近边挂载 |
