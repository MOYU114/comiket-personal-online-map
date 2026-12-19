# M9 · 动线视觉升级与恒速镜头跟随模拟（Issue 1 & Issue 2）— 测试文档

## 1. 测试计划

| 编号 | 测试项 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T9-1 | 屏幕固定线宽与 2× 白色 Halo | SVG 路线含 `vector-effect="non-scaling-stroke"`，PC `4px/8px`、手机 `5px/10px`，彻底移除细虚线 `stroke-dasharray` | ✅ 通过 |
| T9-2 | 均匀方向箭头与三态样式 | `sampleRouteArrows` 在长短路段均输出均匀切线箭头；`visited` / `next` / `upcoming` 样式与层级正确 | ✅ 通过 |
| T9-3 | 恒速播放与 0.6s 逐摊停顿 | 播放时长与路径距离严格线性正比（无 2.4–7.5s 压缩）；`0.5×`/`1×`/`2×` 倍速、暂停/继续/停止、600ms 停顿状态机准确 | ✅ 通过 |
| T9-4 | 跨馆切页与平滑镜头跟随 | 跨馆步骤触发 `onMapChange` 自动切页；`MapViewport.lerpToWorldPoint` 平滑收敛；用户交互暂停跟随并显示「回到当前位置」，PC/手机双端均支持「自动跟随」开关 | ✅ 通过 |
| T9-5 | 全量回归、语法与严格 CSP | `unittest discover -s tests -v` 58/58 全绿，`node --check` 全部前端 JS 通过，零内联 `onclick=` | ✅ 通过 |

## 2. 实测记录
- **特性分支 `feat/m9-route-style-playback` · `2026-12-18 22:15 +08:00`**：
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m9-route-style-playback` → **OK**
  - `python3 -m unittest discover -s tests -v` → **58 / 58 PASS**（`9.674s`，含新增 `tests/test_route_style_playback.py` 3 组端到端与 Node.js 引擎测试）
  - `node --check static/core/map_viewport.js static/core/route_playback.js static/app.js static/mobile.js` → **OK**

- **集成回归（`test/integration` 合并 archive + M8 + M9 + M3 + M4 + M5）· `2026-12-18 22:22 +08:00`**：
  - `python3 -m unittest discover -s tests -v` → **74 / 74 PASS**（`11.033s`，与 M3/M4/M5/M8 全部前端模块联调绿灯，零内联 `onclick=`）。
