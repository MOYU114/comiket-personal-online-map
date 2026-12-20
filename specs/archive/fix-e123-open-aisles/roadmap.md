# Task Roadmap

- [x] 移除 `data/nav_obstacles_C109.json` 中 `e123` 的 4 段假中段隔墙
- [x] 将 `scripts/build_nav_graph.py` 中 `e123` 五条横通道改为全线直通网格并重生成路网与 golden vectors
- [x] 修正 `static/app.js` 全体总览布局（去掉 `w3`，`s12` 移到 `w12` 正上方，修复卡片文字重叠）
- [x] 更新 `test_fix_nav_daily_regions.py`、`test_nav_mesh_routing.py`、`test_m29_waypoints.py` 并跑通双环境全量单测与远端 CI
