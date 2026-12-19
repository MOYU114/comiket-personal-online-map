# M4 · Task Roadmap

- [x] 采集并配置东京 Big Sight（東1-3 / 東7 / 西1-2 / 总览）WGS-84 4 点单应性控制锚点至 `data/event_config.json`
- [x] 实现 `static/core/geo_calibration.js`（DLT 3×3 单应性求解、场馆内外判定、精度半径换算、EMA 跳点平滑滤波、走廊吸附、下一未买站测距）
- [x] 在前端接入 GPS 自由开关（默认关闭零后台耗电）、`#gpsLayer` 蓝点/精度圈/朝向扇形图层与「🧪 模拟走馆」回放模式（`static/gps_nav.js` + `static/gps_nav.css`）
- [x] 实现「保底原路线跟随」状态条与近点一键「✓ 打卡已买」（绝不篡改用户既定路线）
- [x] 编写坐标校准、场馆内外判定、EMA 滤波与走廊吸附单测（`tests/test_m4_gps_nav.py`）并同步更新 `specs/m4-gps-nav/testing.md`
