# M2 · 真矢量地图引擎与无损超清缩放 — 详细设计

## 1. 底图矢量化方案（100% 纯矢量无损，不做降级妥协）
- 官方源为 B4 矢量 PDF（`C109Map_e123_B4.pdf`、`e7`、`w12`）。
- 升级 `scripts/fetch_maps.py`：
  - 将官方 B4 矢量 PDF **直接无损转换为纯 SVG 矢量底图**（`static/maps/{e123,e7,w12}.svg`），文字转路径确保跨平台/跨手机字体完全一致且不缺字；
  - 严禁再降级为位图 PNG，保证任意缩放倍率下边缘绝对锐利如印刷原稿。
- 在 `data/event_config.json` 中更新各馆底图引用路径指向 `.svg`，保持 `(0..100%, 0..100%)` 归一化坐标系与现有 `backend/coords.py` 100% 兼容，零偏移！

## 2. SVG `viewBox` 缩放数学模型
- 基础坐标系固定为 `W = 1800, H = 1270`（与现有坐标投影完全一致）。
- 维护视图状态：`vb = { x: 0, y: 0, w: 1800, h: 1270 }`，当前缩放倍率 `scale = 1800 / vb.w`（范围 `0.9 ~ 12.0`）。
- **以屏幕点 `(sx, sy)` 为锚点缩放 `factor`**：
  - 将 `(sx, sy)` 映射为当前 SVG 世界坐标 `(wx, wy)`；
  - 新宽高 `nw = clamp(vb.w / factor, W / 12, W / 0.9)`，`nh = nw * H / W`；
  - 新左上角 `nx = wx - (sx / stageRect.width) * nw`，`ny = wy - (sy / stageRect.height) * nh`；
  - 直接设置 `svg.setAttribute("viewBox", ...)`，彻底告别 CSS `transform: scale()` 的模糊贴图！
- **LOD 缩放变量**：将 `--pin-scale`、`--route-stroke` 等 CSS 变量绑定到 `scale = W / vb.w`，保障高倍缩放下的精致视觉比例。
