# M26 设计

## 根因假设与确认路径
M13 builder 当前以同一 block 的连续 booth cell 聚合岛障碍，并从障碍间隙提取泳道；M20 editor 又从 nav edges 合并泳道。M26 先以 `booth_cells_C109.json` 为唯一摊位几何源重建 nav graph，再用三馆邻接/边覆盖测试确认灰色分隔带不是 booth cell 和 obstacle。

## 数据流
`booth_cells_C109.json` → `scripts/build_nav_graph.py` → `data/nav_graph_C109.json`；
同一 cells 记录的 `aisle_xy` → backend `coords.resolve_booth_coords` / JS data provider；
同一 nav edges → `manual_route_editor.lanesFromNavGraph` / `snapPoint` / router。

## 修复策略
- builder 只将真实 booth cell bbox 聚合为岛障碍，禁止用 separator/渲染灰格生成 obstacle。
- 不裁剪中间泳道的 candidate lines；lane 投影后必须检查落点不在 cell 内，优先真实 nav edge。
- 终点 attachment 使用 cell 的 `facing_aisle` 与 `aisle_xy`，对半格按 M23 的 a/b 方向保持同一侧。
- 为 e123、e7、w12 增加岛间 edge 覆盖断言、随机中间泳道吸附断言、aisle 距离阈值断言，并保留现有 M20 Liang–Barsky 路径校验。

## 兼容性
不改 venue 配置和入口规则；旧手绘路径仍由后端按 waypoints 重生。数据文件重建必须记录生成源和统计，评审单 scope_exempt 标明任何 venue 范围文件。
