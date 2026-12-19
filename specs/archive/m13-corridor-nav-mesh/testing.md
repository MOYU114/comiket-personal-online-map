# M13 测试文档（Testing Plan & Verification Log）

## 1. 测试范围与核心用例设计

| 用例编号 | 类别 | 验证内容与通过标准 |
| :--- | :--- | :--- |
| **TC-M13-01** | 图完整性与连通性 | 校验 `data/nav_graph_C109.json` 包含 `e123`、`e7`、`w12` 三馆；每馆所有预设入口均在主连通分量内；所有边均不与本馆岛块障碍、实体隔墙或不可通行设施区相交。 |
| **TC-M13-02** | 4,701 摊位全量挂载 | 遍历 `data/booth_cells_C109.json` 全部 4,701 个摊位（含 `a`/`b`/`ab`），断言每个摊位都能通过无碰撞朝向挂载接入主连通分量，接入短段 `(face_pt -> proj)` 零穿岛、零穿墙。 |
| **TC-M13-03** | 零穿墙几何碰撞回归（核心红线） | 在 `e123`、`e7`、`w12` 各构造 ≥ 70 组对抗性起终点对（合计 ≥ 200 组：含东 1↔东 2↔东 3 跨墙对、相邻背靠背岛块对、同列被横通道/设施阻断对、`e7` 斜壁 `A-01..A-18` 对、`w12` 上下半区 `y=11 ↔ y=88` 对），对规划折线的每一段调用线段-矩形/线段-墙体相交检测，断言相交数严格为 **0**。 |
| **TC-M13-04** | 馆间隔墙门洞绕行 | 验证东 1 与东 2 之间、西 1 与西 2 之间规划路径必经定义好的真实门洞开口坐标，不得在实体墙中段横向穿透。 |
| **TC-M13-05** | 路线排序防隔墙误判 | 验证两摊位直线很近但隔着实体墙时，`travel_cost` 返回真实绕行通道米数，不会误判为紧邻。 |
| **TC-M13-06** | Python ↔ JS 双端同构 | 同一组多馆测试摊位分别调用 `backend/router.py` 与 `node` 运行 `static/core/router.js`，断言输出顺序、各段折线坐标（误差 ≤ 0.01）与总米数完全一致。 |
| **TC-M13-07** | 缺失导航图降级 | 模拟未建模届次（如 `event_code = "C110"`），验证不抛异常并平滑降级至 `corridor_grids`。 |
| **TC-M13-08** | 性能基准 | 含 40 个跨三馆摊位的完整 `plan_route(mode="smart")` 耗时 < 150ms；单次 `find_corridor_path` 耗时 < 15ms。 |
| **TC-M13-09** | 视觉叠图核查 | 运行 `scripts/verify_nav_graph.py` 生成三馆叠图，肉眼确认过道边与官方地图留白完全贴合，无穿岛、无穿墙、无越界。 |

## 2. 建议执行命令（Coder Agent 实现后运行）
```bash
# 1. 重新生成并校验导航图
python3 scripts/build_nav_graph.py --event C109 --verify

# 2. 运行后端全量单测（含 M13 零穿墙测试）
python3 -m unittest discover -s tests -v

# 3. 运行前后端同构测试
node tests/test_js_router_parity.js

# 4. 门禁检查
python3 scripts/agent_guard.py check-branch
python3 scripts/agent_guard.py check-privacy
python3 scripts/agent_guard.py check-spec specs/m13-corridor-nav-mesh
```

## 3. 实测记录
- **2026-12-18（Planner 阶段）**：纯 Spec 四件套定稿（无业务代码改动）；待 `feat/m13-corridor-nav-mesh` 实现后由 Coder Agent 补充实测日志与回归数据。
- **2026-12-19（`feat/m13-corridor-nav-mesh` 实现与全量验证）**：
  - `python3 scripts/build_nav_graph.py --event C109 --verify`：成功生成 `data/nav_graph_C109.json`（41.9 KB；`e123` 338 节点/525 边、`e7` 167 节点/216 边、`w12` 184 节点/258 边，三馆均单连通分量且 0 边碰撞、4,701 摊位与全部入口 100% 无碰撞挂载）。
  - `python3 scripts/verify_nav_graph.py --event C109`：生成三馆叠图并逐图肉眼核查：东 1/2/3 与西 1/2 隔墙仅经大通道门洞穿行、`e7` 右下斜壁 `A-01..A-18` 沿斜向通道贴行、`w12` 下半区经西 1/2 纵横过道及西アトリウム联络通道绕行，无穿墙/穿岛/越界。
  - `python3 -m unittest discover -s tests -v`：全量单测（含 `tests/test_nav_mesh_routing.py` 9 项用例：TC-M13-01..09 与 `tests/test_m3_android_offline.py` 黄金向量同构校验）全部通过；225 组跨岛/跨厅/壁摊/斜壁路径碰撞计数严格为 **0**；单次 `find_corridor_path` 耗时 ~1ms（< 15ms），40 摊位同馆距离矩阵预计算 ~26ms。
  - `node tests/test_js_router_parity.js`：`M13_JS_PARITY_OK`（11 组对抗性双点路径 + 9 摊位跨三馆 `planRoute` 与 Python 输出完全一致）。
  - `node --check static/core/router.js static/core/data_provider.js static/app.js tests/test_js_router_parity.js`：全部通过。
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m13-corridor-nav-mesh`：全部门禁通过。
