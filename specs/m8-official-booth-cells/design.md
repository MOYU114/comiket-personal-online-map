# M8 · 官方 PDF 摊位格精确建模与 a/b 半格拆分 — 详细设计

## 1. 整体数据流

```mermaid
flowchart LR
    PDF["官方 B4 PDF\nC109Map_{e123,e7,w12}_B4.pdf"] --> Builder["scripts/build_booth_cells.py\nPyMuPDF get_drawings()"]
    Builder --> JSON["data/booth_cells_C109.json\n归一化 0..100% 精确格表"]
    JSON --> Coords["backend/coords.py\nresolve_booth_coords() 查表"]
    Coords -->|"命中 exact=True"| API["backend/db.py · router.py · server.py"]
    Coords -->|"未命中降级 exact=False"| API
    API --> UI["static/app.js\n精确点位 / 估算位置标注"]
    PDF --> Verifier["scripts/verify_booth_cells.py\n格数核对 + 半格校验 + 误差报告"]
    JSON --> Verifier
```

## 2. 官方 PDF CAD 矢量提取规则（页面 `1031.810 × 728.504 pt`）

### 2.1 `e123`（東1・2・3）
- **岛块（36 列，144 子块）**：
  - 提取 `types == ('qu',)`、`fill is None`、`17 < w < 21`、`30 < h < 80` 的子块矩形，按 `x0` 降序（右→左）聚类为 36 列，映射至 `イ..ユ`（東1 11 列、東2 14 列、東3 11 列）。
  - 每子块内提取水平分隔线（`h < 1.5, 5 < w < 22`）得到实际格数（自动识别 `イ/ユ` `[7,6,6,7]=52`、`ス/セ/ノ/ハ` `[5,7,7,5]=48`、其余 `[7,8,8,7]=60`）。
  - 右半侧（`x_mid..x1`）自下而上递增（`dir="up"`, `facing_aisle="right"`）；左半侧（`x0..x_mid`）自上而下递增（`dir="down"`, `facing_aisle="left"`）。
- **壁摊 `ア`（91 格：`1..88` + `93..95`，`89..92` 空槽）**：
  - 从外围提取全部竖向壁段（右壁 `x≈984..998`，含 `4..7`、`16..19` 向右偏移的シャッター凹槽；左壁 `x≈41..55`，含 `77..80` 向左偏移的シャッター凹槽）与顶部横向壁段（`y≈155..174`，含 `30..32`、`47..49`、`64..66` 向上偏移的シャッター凹槽，以及单格独立矩形 `ア-25`、`ア-71`）。
  - 每段按内部刻度线精确细分，无刻度线或单格矩形按单格输出。

### 2.2 `e7`（東7）
- **岛块（22 列：上排 `B..M` 12 列 + 下排 `N..W` 10 列，共 41 子块）**：
  - 提取 `types == ('re',)`、`fill is None`、`18 < w < 23`、`30 < h < 130` 的子块，按 `y` 分为上排（`y1 < 380`）和下排（`y0 > 380`）。
  - 提取全部水平分隔线（含首尾 `fill=True` 细矩形与中间 `fill=False` 细线，`h < 1.5, w > 5`），精确切分出 `B..M`（48）、`N`（12）、`O/P`（24）、`Q/R/S`（46）、`T..W`（48）。
- **壁摊 `A`（48 格：`1..48`）**：
  - 斜边壁段 `1..18`（5 个 `qu` 四边形，按 `dir="diag_up_right"` 沿斜边向量均分并计算精确 `a/b/ab` 与轴对齐外接框 `x0..y1`）；
  - 顶部横壁 `19..34`（4 个 `qu`，`dir="left"`, `facing_aisle="down"`, `tier="shutter"`）；
  - 左侧竖壁 `35..48`（4 个 `qu`，`dir="down"`, `facing_aisle="right"`, `tier="shutter"`）。

### 2.3 `w12`（西1・2）
- **岛块（上排 22 列 `き..ふ` + 下排 10 列 `い..か`、`へ..む`，共 94 子块）**：
  - 提取 `23 < w < 26, 35 < h < 120` 去重子块，按 `y_center < 375` 区分上排与下排（避免下排第 4 子块 `y=384..446` 被误切）。
  - 自动识别 `き..さ` / `ね..ふ`（`[11,7,8]=52`）、`し/す/に/ぬ`（`[5,8]=26`）、`せ..な`（`[6,8]=28`）、下排 `い..か` / `へ..む`（`[6,7,6,7]=52`）。
- **壁摊 `あ`（西2：`1..15, 22..61, 66..73`）与 `め`（西1：`1..61, 66..73`）**：
  - 分别提取底壁（15 格）、外侧竖壁（含单格シャッター凹槽 `34..36` 及西1 `19..21`）、顶壁（含单格シャッター凹槽 `43..45`、`52..54`）、中庭内壁（`58..61`）与内侧竖壁（`66..73`）。

## 3. 落盘 Schema（`data/booth_cells_C109.json`）

每格记录包含：
```json
{
  "event": "C109",
  "hall": "東1",
  "map_id": "e123",
  "block": "ア",
  "number": 4,
  "x0": 96.053,
  "y0": 58.822,
  "x1": 96.693,
  "y1": 60.095,
  "a": [96.37, 59.78],
  "b": [96.37, 59.14],
  "ab": [96.37, 59.46],
  "dir": "up",
  "facing_aisle": "left",
  "aisle_xy": [94.6, 59.46],
  "tier": "shutter"
}
```
- 索引键格式：`"{map_id}:{block}:{number}"`（例：`"e123:ア:4"`、`"e7:A:1"`、`"w12:あ:58"`），单次哈希查表 `O(1)`。

## 4. `a` / `b` / `ab` 拆分与 `facing_aisle` 规则
- 轴对齐格（`up/down/left/right`）：沿递增方向将格区间 `[0, 1]` 切为两半：`a` 位于 `0.25`、`b` 位于 `0.75`、`ab`（及未写后缀）位于 `0.50`；
- 斜边四边形格（`diag_up_right`）：沿四边形起始短边中点 `P0` → 终止短边中点 `P1` 向量分别插值 `0.25`（`a`）、`0.75`（`b`）、`0.50`（`ab`）；
- `aisle_xy`：按 `facing_aisle` 方向偏移至相邻通道中心，并对齐 `event_config.json` `corridor_grids`，保证 `router.py` 寻路不穿岛。

## 5. `backend/coords.py` 查表与降级策略
1. 懒加载并缓存 `data/booth_cells_{event}.json`（默认 `C109`，支持通过 `config["event_code"]` 或环境变量覆盖）；
2. 解析输入摊位字符串得到 `(map_id, hall_hint, block, number, suffix)`：
   - 查表命中：直接返回精确 `a`/`b`/`ab` 坐标（保留 2 位小数）、`ax/ay`、`hall`、`booth_tier`、`exact: True`、`dir`、`facing_aisle`、`cell_bbox: [x0, y0, x1, y1]`、`note: f"{hall} 官方PDF精确定位"`；
   - 查表未命中（如缺号 `東3 ア-89a`、越界 `東7 N-20a` 或未知同音/新增区块）：降级走经验估算公式，仍尽量返回合理坐标并明确标记 `exact: False`、`note: f"{hall} 估算位置（官方格表未命中）"`。
3. `_row_to_booth`（`backend/db.py`）附加 `"exact": bool(resolved["exact"]) if resolved else False`，前端在坐标预览、摊位卡片/表格、地图弹窗中对 `exact === false` 统一展示“估算位置”提示徽标。

## 6. 风险与边界
- **未来届次（C110+）换 PDF**：通过 `python3 scripts/build_booth_cells.py --event C110` 即可重新提取；若未来官方 PDF 修改块序或新增区，脚本会输出提取统计并由 `verify_booth_cells.py` 校验完整性。
- **兼容性**：保留 `resolve_booth_coords` 既有返回字段，仅增量补充 `dir`、`facing_aisle`、`cell_bbox`；更新旧测试中针对原误差坐标的断言（如 `東1 ア-04ab` 真实シャッター凹槽 `x≈96.37%`）。
