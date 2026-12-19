# M23 · 详细设计：逆时针外圈 a/b 半格生成

## 1. 现状与问题定位

数据流：

```
官方 B4 PDF --scripts/build_booth_cells.py--> data/booth_cells_C109.json
   --backend/coords.py / static/core/coords.js (resolveBoothCoords)--> 摊位 x/y/ax/ay/dir/cell_bbox
   --> DB (cell_dir/space_half) --> 地图涂色(app.js) / M21 面板 / 路线 / PDF 导出(pdf_exporter.py)
```

`backend/cell_geometry.py` 与 `static/core/cell_geometry.js` 的 `compute_half_cell_polygon(bbox, dir, half)` 已经实现「`dir` = 编号递增方向，a 上游、b 下游」：`up`→a 下 b 上；`down`→a 上 b 下；`left`→a 右 b 左；`right`→a 左 b 右；`diag_up_right`→a 左下 b 右上。因此**几何函数无需改语义**。

问题在生成阶段 `scripts/build_booth_cells.py::_extract_island_column_cells()`：它把每个岛（sub-block，2 列 × N 行）的所有格子都按列赋予 `dir="up"`（右列）/ `"down"`（左列），顶端/底端行本应逆时针拐弯改为竖切。壁摊/门摊使用各自墙面的编号递增方向，`_compute_ab_axis()` 的 a/b 结果本就满足「沿行进方向先 a 后 b」，无需改动。

## 2. 规则建模

以 `@image#1` 的岛（東1 ウ 最下方岛，右列 01–07 自下而上、左列 54–60 自上而下）为例：

| 位置 | 行进方向 | 分割 | a | b | `dir` |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 左列中间行 | 上→下 | 横切 | 上 | 下 | `down` |
| 右列中间行 | 下→上 | 横切 | 下 | 上 | `up` |
| 顶端行（54 / 07） | 右→左 | 竖切 | 右 | 左 | `left` |
| 底端行（60 / 01） | 左→右 | 竖切 | 左 | 右 | `right` |

统一不变量：`a - b` 与 `dir` 的反向同号（`UPSTREAM_SIGN`）；`dir` 为 `left`/`right` 时 a/b 同 y，为 `up`/`down` 时同 x。

## 3. 接口与改动

### 3.1 `backend/cell_geometry.py`（单一事实来源）

新增 `ISLAND_RING_CELL_DIRS` 与 `island_half_cell_dir(column, row)`：

- `column ∈ {left,right}`（岛的左右列）、`row ∈ {top,middle,bottom}`（在该岛行序列中的位置）。
- 返回上表的 `dir`；非法入参抛 `ValueError`。
- 模块 docstring 记录 M23 契约，`normalize_cell_dir` / `compute_half_cell_polygon` 保持不变。
- JS 侧 `static/core/cell_geometry.js` 是消费方（按 `dir` 出多边形），无需新增导出；Python/JS 数值等价由既有用例继续保证。

### 3.2 `scripts/build_booth_cells.py`

- 顶层 `sys.path` 注入仓库根，导入 `island_half_cell_dir`。
- 新增 `_island_row_kind(row_idx, row_count)`；`_extract_island_column_cells()` 在每个 sub-block 内按行索引取 `top`/`middle`/`bottom`，调用 `island_half_cell_dir` 得到 `direction` 传给 `_make_cell`。
- 右列仍自下而上编号（`range(row_count-1, -1, -1)`）、左列自上而下（`enumerate(intervals)`），`facing_aisle`/`tier`/`corner_nums` 不变。
- `_compute_ab_axis()` 只补 M23 语义说明，公式不变；生成的 `a`/`b` 恰为 `compute_half_cell_polygon` 对应半格多边形的形心（回归测试全表断言）。

### 3.3 重算产物

`data/booth_cells_C109.json` 由 `python3 scripts/build_booth_cells.py --event C109 --local-pdf-dir <本地 B4 PDF>` 从 C109 官方 B4 图重新抽取三张图：

- 1116 个格子变化（279 个岛 × 4 个拐角行格），仅 `dir`/`a`/`b` 变化。
- `cell_bbox`、`ab`、`aisle_xy`、`tier`、`facing_aisle`、编号、`hall`、`map_id` 全部零变化；`stats` 不变。

`scripts/verify_booth_cells.py` 的 `SPOT_CHECKS` 中 10 条角格 `expected_dir` 同步为新值；`_check_point_in_half` 继续用 `cell["dir"]` 判定，无需改逻辑。

`scripts/export_golden_vectors.py` 生成路线向量时使用与 `tests/test_m3_android_offline.py` 一致的 legacy parity 配置（去掉 `hall_entrances`），修复既有 `w_atrium` 场景在当前配置下无法生成的问题；`tests/fixtures/golden_vectors.json` 重新导出（角格解析坐标与路线终点随之更新）。

### 3.4 消费方（无代码改动，均通过 `dir`/`a`/`b` 自动生效）

| 消费方 | 路径 | 使用方式 |
| :--- | :--- | :--- |
| 地图半格涂色 / 分隔线 | `static/app.js` | `b.cell_dir` → `cg.computeHalfCellPolygon`；`cg.computeCellDivider` |
| M21 选展位面板 | `static/core/booth_selector.js`、`static/app.js::updateLocationPreview` | `coords.cellsForConfig` → `validate` → `ComiketCoords.resolveBoothCoords` |
| 路线终点 | `backend/coords.py`、`static/core/coords.js`、`backend/router.py` | `a`/`b` 作为 `x/y`，`ay` 对齐半格 y，走廊终点随之更新 |
| PDF 导出 | `backend/pdf_exporter.py::_resolve_booth_cell_meta` | `_lookup_raw_cell` 读 `dir` → `compute_half_cell_polygon` / `compute_cell_divider` |

### 3.5 既有测试同步

`tests/test_booth_cells.py`、`tests/test_m12_cell_highlight.py`、`tests/test_ci_workflow.py`、`tests/test_hall_routing.py` 中因角格方向变化而失效的取样/期望值改为同方向的有效格子或新值（例如 `東1 カ-45` → `東1 カ-44`，`東7 I-13a` 徽章锚点 → `[27.9066, 31.4015]`，走廊终点 y `83.74` → `84.06`，`approach_meters` `86` → `87`）。新增 `tests/test_m23_ab_half_cells.py`（9 项）。

## 4. 边界与风险

- **不迁移**：无 schema 变更；已有用户摊位记录只在新格表下解析出新的显示位置。
- **路线/距离微变**：角格 `ay` 由半格 y 变为整格中心 y，个别 `approach_meters`/`corridor_pts` 末端变化 1 米量级，已同步期望值。
- **PyMuPDF 可选**：格表是静态产物，运行时不依赖 fitz；仅重算脚本与 M11 PDF 导出测试依赖。测试需覆盖装 / 不装两种环境。
- **性能用例抖动**：`test_nav_mesh_routing` 的计时断言受机器负载影响，单独复跑通过；未放宽阈值。
- **PDF 重算来源**：本地 `C109Map_all_B4.pdf` 的第 1–3 页拆分为 `C109Map_{e123,e7,w12}_B4.pdf`，与原格表逐格复现一致（改动前 `cells` 完全相等）后才应用修正。

## R1 离线存量坐标

在 offline 范围的 static/core/data_provider.js 的 _rowToBooth 统一读取同图精确 CAD 点和方向。is_custom 是创建来源，不代表手动坐标。依赖 M23 04ade1d。
