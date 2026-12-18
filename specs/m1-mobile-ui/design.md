# M1 · 移动端 Web 深度适配 — 详细设计

## 1. 布局与断点设计
- **桌面端（`>= 900px`）**：维持现有双栏工作区（左地图+动线、右清单），体验零退化。
- **平板/窄屏（`768px ~ 899px`）**：单栏纵向流式布局。
- **手机端（`< 768px`）**：
  - 顶栏压缩为单行：事件徽章 + 日程快速切换 + 汉堡「更多工具」抽屉按钮（收纳从 X 添加、云盘同步、导入/导出 CSV、导出 MD、密码、退出）。
  - 主视口按底部 Tab（`ui.mobileTab`：`map` / `route` / `list`）独占高度（`100dvh` 扣除顶栏与底栏），避免双重滚动条。
  - 点击图钉时，`.map-popover` 在移动端切换为固定底部滑出的 `.mobile-sheet` 抽屉，顶部带拖拽指示条与大按钮。

## 2. 多点触控手势状态机
- 维护活跃指针映射 `activePointers = new Map<pointerId, {x, y}>()`：
  - `size === 1`：单指平移（`panBy(dx, dy)`）；
  - `size === 2`：记录初始两指距离 `d0` 与中点 `(cx, cy)`，每帧计算 `factor = d1 / d0` 调用统一缩放接口 `zoomAt(factor, cx, cy)`（与 M2 的 SVG `viewBox` 接口解耦对接）；
  - 双击（间隔 < 280ms）快速在 `1x` 与 `2.8x` 间切换。

## 3. PWA 配置
- 新增 `static/manifest.json`（`display: standalone`、`theme_color: #2563eb`）并在 `static/index.html` 中引入；确保 `backend/server.py` 静态路由正确返回 `application/manifest+json`。
