# 设计说明：東1・2・3 无中段隔墙路网 & 全体总览布局修正

## 1. 東1・2・3 路网与障碍物
- `data/nav_obstacles_C109.json`：删除 `e123.walls` 中 4 段历史虚构中段隔墙（`e3_e2_wall_upper`、`e3_e2_wall_lower`、`e2_e1_wall_upper`、`e2_e1_wall_lower`）与对应旧 `doorways`，仅保留南北端结构柱（`e3_e2_wall_top/south`、`e2_e1_wall_top/south`）。
- `scripts/build_nav_graph.py`：`reviewed_lanes()` 中 `e123` 改为与 `s12` 相同的连续 `mesh(columns(...), [25.2, 34.6, 45.25, 56.3, 65.2])`，自动通过 `anchors` + `turns` 补齐所有席位前纵巷并在全部交点切分。
- 重新生成 `data/nav_graph_C109.json` 与 `tests/fixtures/golden_vectors.json`。

## 2. 全体总览布局 (`static/app.js`)
- `OVERVIEW_ZONES` 与 `OVERVIEW_ANCHORS` 移除 `w3`，将 `s12` 置于 `w12` 正上方（`x=1300, y=290`），中间连线改为「西南联络通道 (~5分)」。
- 适当加宽 `w12`/`s12` 至 `380`、加高 `e123`/`e7`/`w12` 至 `280` 并微调列表行距，消除标题与已选徽章及末尾提示文字重叠。
