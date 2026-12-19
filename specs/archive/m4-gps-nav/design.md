# M4 · 现场 GPS 定位与地图校准 — 详细设计

## 1. 单应性变换（Homography）校准模型
- 在 `data/event_config.json` 中为每张地图配置至少 4 个东京国际展示场建筑角点控制对 `[{lat, lng, x, y}, ...]`。
- 实现 `static/core/geo_calibration.js`：
  - 基于 4 对控制点求解 3×3 投影变换矩阵 $H$（DLT 算法），支持 `(lat, lng) -> (x%, y%)` 映射与精度半径（米 → SVG 像素）换算；
  - 边界检测：若映射结果超出 `[-8%, 108%]` 或距场馆中心 > 1500m，返回 `{in_venue: false}`；
  - 指数平滑滤波（EMA）+ 可选走廊节点投影吸附（Corridor Snapping）。

## 2. 定位提供者与 UI 呈现
- 优先使用 Capacitor `@capacitor/geolocation`（Android 原生高精度定位），Web 端自动回退至 `navigator.geolocation.watchPosition`；
- 在 SVG 地图顶层渲染 `#gpsLayer`（蓝点 + 呼吸动画 + 精度半透明圆环 + 朝向扇形）；
- 底部跟随状态条显示「距下一站 `<artist> (<booth>)` 约 Xm」与一键「✓ 打卡已买」。
