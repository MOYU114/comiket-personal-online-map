# M13 任务路线图（Task Roadmap）

- **目标实现分支**：`feat/m13-corridor-nav-mesh`（从最新 `main` 切出；M8/M9 已于 `c1d5117` 合入 `main`，无阻塞前置依赖）
- **预期评审文档**：`docs/reviews/phase-m13-review.md`

## 任务拆分
- [ ] **T1 障碍与门洞建模**：对照 `C109Map_{e123,e7,w12}_B4.pdf` 梳理三馆外边界、东 1/2/3 与西 1/2 实体隔墙及真实大通道门洞、救护室/本部等不可通行区，落盘 `data/nav_obstacles_C109.json`。
- [ ] **T2 离线导航图构图脚本**：编写 `scripts/build_nav_graph.py`，基于 `data/booth_cells_C109.json` + `data/nav_obstacles_C109.json` 自动生成 `data/nav_graph_C109.json`，内置障碍碰撞裁剪与单连通分量自检。
- [ ] **T3 视觉叠图校验脚本**：编写 `scripts/verify_nav_graph.py`，输出三馆通道图 + 障碍区 + 代表路线叠图并人工核查隔墙门洞与斜壁贴合度。
- [ ] **T4 后端零穿墙寻路改造**：更新 `backend/router.py`（加载 `nav_graph`、实现朝向感知无碰撞 `attach_point_to_nav_graph`、废除穿墙 `same-aisle shortcut`、增加 `plan_route` 单源距离矩阵缓存与回退机制）并更新 `backend/server.py` 暴露 `/api/nav-graph`（或并入 `/api/config`）。
- [ ] **T5 前端同构寻路与离线同步**：同步更新 `static/core/router.js`、`static/core/data_provider.js` 及 `static/app.js` / `static/mobile.js`（加载导航图，保证离线与线上路线完全一致；与 M9 动线渲染和回放无冲突衔接）。
- [ ] **T6 几何零碰撞与同构测试补齐**：新增 `tests/test_nav_mesh_routing.py` 与 Node 侧同构校验脚本，覆盖全部 4,701 摊位可达性、≥ 200 组跨岛/跨厅/壁摊/斜壁路径零穿墙断言、Python↔JS 数值一致性和性能基准。
- [ ] **T7 文档同步与提审**：同步更新 `specs/m13-corridor-nav-mesh/testing.md`，合入 `test/integration` 并同次推送 `docs/reviews/phase-m13-review.md` 提请 Claude 独立审查。
