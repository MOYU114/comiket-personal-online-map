# M4 · 测试文档

## 1. 测试用例清单
| 编号 | 场景 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T4-1 | 坐标校准精度（DLT Homography） | `e123`、`e7`、`w12`、`overview` 四张地图 4 组锚点角点重投影误差 `< 0.02%`，内部中心点准确落在场馆中部，精度半径正确换算为 SVG 像素 | ✅ 通过 |
| T4-2 | 场馆外边界判定 + EMA 滤波 + 走廊吸附 | 涉谷站与纽约坐标正确返回 `in_venue: false`（`too_far`）；EMA 滤波器有效抑制 45% 室内跳点；走廊吸附精确落到印刷走廊网格；`findNextUnboughtStop` 跳过已买摊位并计算距下一站米数 | ✅ 通过 |
| T4-3 | GPS 开关与静态原路线保护 | 默认 `aria-pressed="false"`（零后台定位耗电）；支持「🧪 模拟走馆」非场馆体验；严格 CSP 零内联 `onclick=`；`node --check` 通过 | ✅ 通过 |

## 2. 实测记录（分支 `feat/m4-gps-nav` · `2026-12-18 21:27 +08:00`）
- 执行命令：`python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m4-gps-nav && python3 -m unittest discover -s tests -v && node --check static/core/geo_calibration.js && node --check static/gps_nav.js`
- 结果：**46 / 46 PASS**（含新增 `tests/test_m4_gps_nav.py`）。

- **集成回归（`test/integration` 合并 archive + M8 + M9 + M3 + M4 + M5）· `2026-12-18 22:22 +08:00`**：
  - `python3 -m unittest discover -s tests -v` → **74 / 74 PASS**（`11.033s`，含 `tests/test_m4_gps_nav.py` 与严格 CSP 回归）。
- **Phase 2 Round 1 评审修复（`fix/phase-2-review` · R1）· `2026-12-18 22:41 +08:00`**：
  - **R1**：`static/app.js` 显式暴露 `window.__COMIKET_UI__ = ui;`，修复 `gps_nav.js` 与 `realtime_reroute_ui.js` 读取 `getUi()` 返回 `null` 的问题；
  - 新增 `test_r1_app_js_exposes_comiket_ui_and_gps_simulation_reads_live_route`，在真实 DOM/VM 沙箱中加载 `geo_calibration.js` + `gps_nav.js` 触发 `toggleSimulation()`，验证跟随条正确显示下一未买摊位名（`TargetCircleA`）与距离且沿 `corridor_pts` 派发 `comiket:gps-position`，不再误报「今日规划摊位已全部打卡完成」。
  - 全量验证：`python3 -m unittest discover -s tests -v` → **78 / 78 PASS**。
