# M41 设计

## 数据流

`static/app.js` 读取 `ui.showCellGrid/ui.showRoute/ui.showUnselected/ui.showLabels`，与默认开启的区域开关组成弹窗快照。下载当前日或全部日程时，五项快照进入 `POST /api/export/pdf`；GET 端点采用同一解析器。

服务器将参数校验成 Python `bool` 后传给 `generate_route_pdf`。导出器仍复用 `export_routes`、`load_booth_cells`、`compute_half_cell_polygon`、`compute_cell_divider` 和 `polygon_to_world`。

## 图层顺序

1. 官方 SVG 底图。
2. `show_regions` 自定义区域半透明多边形与图例。
3. `show_grid` 官方摊位格淡灰细线。
4. 选中摊位半格/整格色块；`show_unselected` 追加浅灰未选半格。
5. `show_route` 路线白边、蓝线、箭头、途经点和 `#序号` 徽标。
6. `show_labels` CJK 标签气泡与短引线。

区域 helper 先执行 `PRAGMA table_info(map_regions)`：有 `day` 列时按列查询；无列时查询旧表并仅在 body 存在 `day` 时过滤。区域名和颜色在 PDF 中经 `safe_text`/白名单路径处理，前端动态内容使用 `textContent` 或 `escapeHtml`。

## 兼容性与风险

- M11 调用不传开关时沿用默认输出。
- 缺 PyMuPDF 时仍惰性返回 503，服务器其余接口可导入。
- 区域表不存在或损坏时忽略区域层，不阻断 PDF 导出。
- 南馆通过 `南1/南2 -> s12` 的统一摊位解析使用官方 `booth_cells_C109.json`。
