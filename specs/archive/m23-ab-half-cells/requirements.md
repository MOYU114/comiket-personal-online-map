# M23 · 修正摊位格 a/b 半格划分方向（scope: venue）

## 1. 需求背景

Comiket 官方会场图中，每个岛摊按**外圈逆时针**编号并分 a/b 半格。当前 C109 `data/booth_cells_C109.json` 把岛摊顶端/底端那一行格子也按列方向横切，导致 a/b 显示位置与官方规则不符；截图（@image#1 `Clipboard_Screenshot.png`，島 54–60 / 01–07）标出了正确划分。

### 官方规则（验收依据）

- 左列（编号自上而下递增）的格子**横切**：a 在上、b 在下。
- 右列（自下而上递增）**横切**：a 在下、b 在上。
- 岛的**顶端那一行**格子**竖切**：a 在右、b 在左。
- 岛的**底端那一行**格子**竖切**：a 在左、b 在右。
- 壁摊、门摊（shutter）同样沿各自所在墙面的**逆时针方向**分 a/b：沿行进方向先 a 后 b。
- 统一表述：`dir` = 编号递增（逆时针行进）方向；a 位于上游半格（朝较小号一侧），b 位于下游半格（朝较大号一侧），分割线与行进方向垂直。

## 2. 目标与范围

1. 修正 `cell_geometry` / `booth_cells_C109.json` 的半格生成逻辑，**东 123（e123）、东 7（e7）、西 12（w12）三张图全部重算**。
2. 地图半格涂色、M21 选展位面板、路线终点、PDF 导出都使用新的半格位置。
3. 补测试：用截图那个岛（54–60 / 01–07）断言每格 a/b 的位置；壁摊、门摊各至少一例。
4. 已有数据只是显示位置变化，**不需要迁移**（无 DB schema / 存量数据改写）。

## 3. 非目标

- 不改摊位编号顺序、区块归属、tier（corner/island/wall/shutter）、`cell_bbox`、`ab` 整格中心、`facing_aisle`、`aisle_xy`。
- 不改 `compute_half_cell_polygon()` / `compute_cell_divider()` 的既有几何语义（给定 `dir` 时它们本就满足「上游 a、下游 b」），只修正生成阶段选出的 `dir`。
- 不做任何 `main` 合入、不改 `supervisor_signoff`、不做线上发布。
- 不引入新的运行时依赖；PyMuPDF 仅用于本地从官方 B4 PDF 重算格表。

## 4. 验收标准

| # | 验收项 | 判定方式 |
| :-- | :--- | :--- |
| AC1 | 三张图格表由修正后的生成逻辑重算，`total=4701`、`by_map={e123:2187,e7:1014,w12:1500}` 不变 | `python3 scripts/build_booth_cells.py --event C109 --local-pdf-dir <B4 PDF>` 与 `verify_booth_cells.py` |
| AC2 | 279 个岛、共 1116 个顶/底端行格子的 `dir` 改为 `left`/`right`（竖切），其余不变；`cell_bbox`/`ab`/`aisle_xy`/`tier` 零变化 | 结构回归测试 + 生成前后 diff |
| AC3 | 截图岛 14 格每格 a/b 位置与规则一致 | `tests/test_m23_ab_half_cells.py` |
| AC4 | 壁摊、门摊各至少一例，满足沿墙面逆时针先 a 后 b | 同上 |
| AC5 | 地图涂色、M21 面板、路线终点、PDF 导出取新半格位置 | 同上 + 浏览器截图前后对比 + 相关既有测试同步 |
| AC6 | 全量测试在装 / 不装 PyMuPDF 两种环境通过 | `unittest discover -s tests -q` |
| AC7 | 同次推送带 `docs/reviews/phase-m23-review.md`（`READY_FOR_REVIEW`，`reviewed_commit` 填特性分支提交） | 评审单与 `test/integration` 推送记录 |

## R1 离线存量坐标

AC5：历史离线展位重开后四坐标与精确格表和新记录一致，保留手动定位、未解析、pending、跨图和企业展位，不迁移。
