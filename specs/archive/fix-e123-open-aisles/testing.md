# 测试与验证记录

## 覆盖测试
- `scripts/build_nav_graph.py --verify`：四馆全部单连通分量、5601 格 0 碰撞；`e123` 五条横通道（`25.2 / 34.6 / 45.25 / 56.3 / 65.2`）均 40 列 39 边、零断点。
- `tests/test_fix_nav_daily_regions.py`：新增 `test_e123_all_five_horizontal_aisles_are_continuous_without_gaps` 与 `test_overview_layout_places_south_above_west_without_corporate`。
- `tests/test_nav_mesh_routing.py`：验证 `東1 シ-30a <-> 東2 ス-30b` 走直通横通道、`西1 <-> 西2` 仍走 R3 中庭通道。
- `tests/test_m29_waypoints.py`：移除假隔墙后 `東1 カ-48a -> 東3 ヒ-02a` 实距由 `181m` 变为 `173m`，Python 与 JS 双端一致。
- `node tests/test_js_router_parity.js` & `node --check static/app.js`：通过。
- 双环境全量测试（`without-pymupdf` 56 模块 + `with-pymupdf` 56 模块）：全部通过。
