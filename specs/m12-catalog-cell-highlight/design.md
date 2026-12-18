# 详细设计：Comiket Web Catalog 风格 `a/b/ab` 精确半格色块填色（M12 · `m12-catalog-cell-highlight`）

## 1. 分支与前置依赖
- 实现分支：`feat/m12-catalog-cell-highlight`（**待 `phase-2` 合入 `main` 后，从最新 `main` 切出**；若需提前并行开发，须明确基于 M8+M9 分支并在评审单写明依赖）；
- 评审单：`docs/reviews/phase-m12-review.md`，`reviewed_commit` 填写 `feat/m12-catalog-cell-highlight` 分支最新提交 SHA。

## 2. 数据透传与半格几何计算（SSOT）

### 2.1 后端与同构 JS 透传字段
M8 `data/booth_cells_C109.json` 与 `backend/coords.py` 已产出每个摊位的 `cell_bbox: [x0, y0, x1, y1]`、`dir`（`up | down | left | right | diag`）与 `facing_aisle`。
- 在 `backend/db.py` `_row_to_booth()`（以及 M3 同构 `static/core/coords.js`）向前端 `/api/booths` 透传轻量几何字段：
  - `cell_bbox`: `[x0, y0, x1, y1]`（百分比坐标，未命中格库时为 `null`）；
  - `space_half`: `"a" | "b" | "ab"`（由摊位号后缀解析）；
  - `cell_dir`: `"up" | "down" | "left" | "right" | "diag"`；
  - `facing_aisle`: `"left" | "right" | "up" | "down"`；
  - 对于东7斜壁（`dir == "diag"`）：可选在 `booth_cells_C109.json` 或由 `a / b` 中心点与格宽反推倾斜四顶点 `cell_poly: [[x,y] × 4]`，使斜壁半格贴合 53° 斜角边线。

### 2.2 纯函数：半格矩形/多边形切分（`static/core/cell_geometry.js` + Python 同构函数）
给定 `cell_bbox = [x0, y0, x1, y1]`、`cell_dir`、`space_half`（以及斜壁 `a/b` 点）：
- `cell_dir === "up"`（编号自下而上递增，如岛右排、东1右墙、西1/2外墙）：
  - `midY = (y0 + y1) / 2`
  - `a` → `[x0, midY, x1, y1]`（下半格）
  - `b` → `[x0, y0, x1, midY]`（上半格）
  - `ab` → `[x0, y0, x1, y1]`
- `cell_dir === "down"`（编号自上而下递增，如岛左排、东3左墙、东7左墙）：
  - `a` → `[x0, y0, x1, midY]`（上半格）
  - `b` → `[x0, midY, x1, y1]`（下半格）
- `cell_dir === "left"`（编号自右向左递增，如顶墙横排）：
  - `midX = (x0 + x1) / 2`
  - `a` → `[midX, y0, x1, y1]`（右半格）
  - `b` → `[x0, y0, midX, y1]`（左半格）
- `cell_dir === "right"`（编号自左向右递增，如西1顶墙、西2底墙）：
  - `a` → `[x0, y0, midX, y1]`（左半格）
  - `b` → `[midX, y0, x1, y1]`（右半格）
- `cell_dir === "diag"`（东7东南斜壁 `A-01..18`）：
  - 沿 `a → b` 单位方向向量 $\vec{u}$ 与法向量 $\vec{n}$ 构造精确倾斜四边形，按中点一分为二输出 4 顶点 `<polygon>`，保证 `a` 与 `b` 半格严格无缝拼合。

## 3. SVG 分层与 Catalog 风格视觉设计（`static/app.js`、`static/styles.css`、`static/core/map_viewport.js`）

### 3.1 图层顺序（叠加在底图上、动线与标号清晰分层）
1. `layerMapBase`：官方纯矢量底图 SVG
2. `layerBoothCells`：**`a/b/ab` 精确半格/整格色块层**（紧贴底图格子，不挡路线！）
   - 未选摊位（当勾选「显示未选」）：淡灰描边半透明框（`fill="#94a3b8" fill-opacity="0.22"` + 细灰框），点击即可选中；
   - 已选摊位：按优先级高对比填色（`fill-opacity="0.72"`，已买用 `#059669` + 对角轻斜纹或小勾选态），外描边使用高饱和实色（`vector-effect="non-scaling-stroke"`，约 `1.8px`）；
   - 当前聚焦/选中态：外加高对比 `#0f172a` 2.5px 边框 + 柔和外晕；
   - 同格双摊（`a` 和 `b` 均存在）：在两半格分界处画 `1px` 白色细隔线，各自作为独立 `.map-cell-hit` 可点击元素绑定 `data-id`。
3. `layerRouteHalo` / `layerRouteLines` / `layerRouteArrows`：M9 固定屏幕像素宽动线与方向箭头
4. `layerOrderBadges`：**紧凑 `#序号` 徽标层**（替代大圆圈 Pin + 杂乱引线）：
   - 位置：默认锚定在半格朝向通道的一侧边缘外微偏（沿 `facing_aisle` 偏移半个徽标半径，不遮挡半格色块本身也不盖住背后相邻列）；
   - 样式：小巧清晰的圆角数字胶囊/迷你徽章（仅显示顺序数字 `1`、`2`、`3` 或优先级字母，不拉长文字气泡），随缩放自适应（1× 时清晰可点，高倍时不挡格）；
   - 保留可选的「显示文字标签」切换开关（默认关闭，保持 Web Catalog 般的极简干净图面；开启后按需显示精简名牌）。
5. `layerTraveler`：M9 模拟小圆点与到站停顿浮标

### 3.2 触控与点击热区保障（移动端）
- 在 1× 缩放下，单个半格在 375px 屏幕上物理宽度较小（~2–3px），为保证手指可轻松点中：
  - 每个已选摊位同时以「半格色块 + 透明扩大点击热区 + `#序号` 徽标」组成同一个 `<g class="map-pin" data-id="...">`；
  - 同格双摊（`a` 与 `b`）在低倍缩放点击若重叠加弹出快捷二选一，或放大后精确点中各自半格。

## 4. 风险与边界
- **风险**：未命中官方格库的摊位（`exact: false`）或 `w3` 企业摊无 `cell_bbox`。
- **缓解**：当 `cell_bbox == null` 时自动优雅降级为既有虚线橙圈「估算位置」标记，不崩溃、不误画方块。
- **兼容性**：需保持现有 `test_mobile_ui.py` / `test_vector_map.py` 中对 `.map-pin` 点击交互与严格 CSP 的全部契约。
