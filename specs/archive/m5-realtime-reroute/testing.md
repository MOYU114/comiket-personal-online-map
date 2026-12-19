# M5 · 测试文档

## 1. 测试用例清单
| 编号 | 场景 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T5-1 | 非破坏性双模式切换与一键还原 | 默认静态模式关闭重算；进入实时模式自动保留 `originalRouteSnapshot`；采纳动态建议后点击「一键还原」瞬时恢复原路线，绝不篡改已保存 `route_order` | ✅ 通过 |
| T5-2 | 偏离检测与收益门限 | 偏离节省 `< 60m` 且 `< 3 分钟` 时抑制弹窗防抖动；偏离节省 `>= 60m` 时准确弹出建议横幅；后端 `plan_route(start_override, start_min_override, exclude_bought=True)` 跳过已买摊位并就近重排 | ✅ 通过 |
| T5-3 | 120 点轨迹压测与 30s 节流 | 90 秒内连续注入 120 个 GPS 点，30s 节流器有效拦截 `>= 115` 次抖动重算（总计算次数 `<= 5`），严格 CSP 零内联 `onclick=`，`node --check` 通过 | ✅ 通过 |

## 2. 实测记录（分支 `feat/m5-realtime-reroute` · `2026-12-18 21:29 +08:00`）
- 执行命令：`python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m5-realtime-reroute && python3 -m unittest discover -s tests -v && node --check static/core/realtime_reroute.js && node --check static/realtime_reroute_ui.js`
- 结果：**47 / 47 PASS**（含新增 `tests/test_m5_realtime_reroute.py`）。

- **集成回归（`test/integration` 合并 archive + M8 + M9 + M3 + M4 + M5）· `2026-12-18 22:22 +08:00`**：
  - `python3 -m unittest discover -s tests -v` → **74 / 74 PASS**（`11.033s`，含 `tests/test_m5_realtime_reroute.py` 与严格 CSP 回归）。
- **Phase 2 Round 1 评审修复（`fix/phase-2-review` · R1 + R2 + R5）· `2026-12-18 22:41 +08:00`**：
  - **R1**：`static/app.js` 暴露 `window.__COMIKET_UI__ = ui;` 使实时重算开关与 GPS 位置事件正确接入当前路线；
  - **R2**：`static/core/realtime_reroute.js` 新增 `buildCandidateRoute()`，采纳建议时基于临时 `route_order` 副本调用 `ComiketRouter.planRoute(..., mode: "custom")` 重建完整连续的 `corridor_pts` 与 `leg_meters`（不篡改原摊位 `route_order`）；`static/app.js` 在 `refreshRouteAndRender()` / `applyCustomOrder()` 派发 `comiket:route-refreshed`，`realtime_reroute_ui.js` 监听后调用 `ctrl.syncExternalRoute()` 同步清除过期动态横幅；
  - **R5**：`realtime_reroute_ui.js` 传入 `ui.routeMode` 与 `ui.ticketType`，`computeCandidateOrder` / `buildCandidateRoute` 不再硬编码 `smart` / `early`；
  - 新增 `test_r2_and_r5_contiguous_corridors_mode_ticket_and_external_route_sync` 断言相邻步走廊首尾相接、`strict`/`pm` 透传及外部刷新同步；全量 **78 / 78 PASS**。
