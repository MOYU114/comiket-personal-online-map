# 测试计划与实测记录（M12 · `m12-catalog-cell-highlight`）

## 1. 测试计划
1. **半格几何切分单测（Node + Python 同构对齐）**：
   - 覆盖全部 5 类朝向（`up`、`down`、`left`、`right`、`diag`）；
   - 断言同一编号格的 `a` 半格与 `b` 半格面积相等、互不重叠，且并集严格等于 `ab` 整格；
   - 断言 `a` 半格包含 `resolve_booth_coords("...a")` 的坐标点，`b` 半格包含 `...b` 的坐标点。
2. **同格双摊与估算降级渲染测试**：
   - 同一编号（如 `東7 I-13a` S 级红 + `東7 I-13b` B 级蓝）渲染出两个独立半格色块与独立 `data-id`；
   - 未命中格库（`exact: false`）摊位回退虚线橙圈，不抛异常。
3. **缩放与 CSP 回归**：
   - 375px 手机与 PC 视口在 1× / 3× / 8× 缩放下验证半格贴合、通道侧 `#序号` 徽标清晰无大面积引线遮挡；
   - `node --check` 覆盖全部新增 JS，严格 CSP 零内联 `onclick=`，全量 `unittest` 全绿。

## 2. 实测记录
- **Spec 定稿时间**：`2026-12-18 23:02 +08:00`（Planner）
- **实现分支**：`feat/m12-catalog-cell-highlight`（基于最新 `origin/main` `01f85c4`）
- **实测命令与结果（2026-12-18）**：
  1. `python3 -m unittest discover -s tests -v`：全量 84 项单测全绿（含新增 `tests/test_m12_cell_highlight.py` 5 项测试）：
     - `test_python_js_geometry_parity_all_five_orientations`：覆盖 `up`/`down`/`left`/`right`/`diag_up_right`（含 `"diag"` 别名与东7斜壁全部 18 格 `A-01..18`）共 75 组半格/整格用例，Python 与 JS 逐顶点位对位完全一致，`area(a) == area(b)` 且 `area(a) + area(b) == area(ab)`，`a`/`b` 半格严格包含各自坐标且互不串入。
     - `test_catalog_palette_and_rgb_parity`：Python 与 JS `CATALOG_COLORS` 及 `get_catalog_style` 全量一致，RGB 归一化元组满足 PyMuPDF `[0, 1]` 契约。
     - `test_db_exposes_cell_metadata_and_estimated_fallback`：验证 `backend/db.py` 透传 `cell_bbox`/`space_half`/`cell_dir`/`facing_aisle`，同格双摊共享 `booth_cell_key`，未命中格库（`exact: False`）与企业摊 `w3` 返回 `cell_bbox: None`。
     - `test_render_map_dual_artist_split_fallback_and_zoom_clicks`：Node 仿真运行 `renderMap()`，验证 SVG 图层顺序（`layerMapBase` → `layerBoothCells` → `layerRoute` → `layerOrderBadges` → `layerTraveler`）、同格双摊 `東7 I-13a`（S 红）+ `東7 I-13b`（B 蓝）无重叠半格与白色分隔线、分离的通道侧 `#序号` 徽标、默认无引线气泡（开启 `showLabels` 可按需展示）、已买斜纹、估算摊橙虚线 + `⚠️估算` 兜底，以及 1× / 3× / 8× 缩放下点击半格与 `#序号` 徽标均准确打开对应画师弹窗。
     - `test_strict_csp_assets_and_mobile_sync`：零内联 HTML 事件处理器、`index.html` 脚本顺序正确、`scripts/sync_mobile_assets.py` 正确重写 `./core/cell_geometry.js`。
  2. `node --check static/app.js static/core/cell_geometry.js static/core/data_provider.js static/mobile.js`：全部通过。
  3. `python3 scripts/agent_guard.py check-branch && python3 scripts/agent_guard.py check-privacy && python3 scripts/agent_guard.py check-spec specs/m12-catalog-cell-highlight`：全部通过。
