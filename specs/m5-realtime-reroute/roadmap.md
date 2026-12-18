# M5 · Task Roadmap

- [x] 扩展 `backend/router.py` 支持任意动态起点 `start_override`、实时时间 `start_min_override` 与跳过已买摊位 `exclude_bought=True`
- [x] 实现非破坏性动态重算核心引擎 `static/core/realtime_reroute.js`（原路线快照、30s GPS 节流、1.5s 已买防抖、`>=60m || >=3min` 收益门限、一键还原）
- [x] 在 UI 增加双模式开关与非破坏性「采纳新路线 / 保持原路线 / 一键还原原路线」横幅（`static/realtime_reroute_ui.js` + `static/realtime_reroute.css`）
- [x] 使用 120 点模拟 GPS 轨迹压测（`tests/test_m5_realtime_reroute.py`）并同步更新 `specs/m5-realtime-reroute/testing.md`
