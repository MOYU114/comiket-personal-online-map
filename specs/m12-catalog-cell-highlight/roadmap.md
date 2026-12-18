# Task Roadmap（M12 · `m12-catalog-cell-highlight`）

> **角色分工**：本 Spec 由 Planner 定稿；代码实现、单测编写与提审由实现 Agent 在 `phase-2` 合入 `main` 后，从最新 `main` 切出 `feat/m12-catalog-cell-highlight` 分支完成。

- [x] **T0（Planner）**：完成 Comiket Web Catalog 风格调研与 `specs/m12-catalog-cell-highlight/` 四件套定稿
- [x] **T1（Coder）**：在 `backend/db.py`（及 `static/core/data_provider.js`）透传 `cell_bbox`、`space_half`、`cell_dir`、`facing_aisle`（保持 `resolve_booth_coords` 契约与 M3 golden vectors 兼容）
- [x] **T2（Coder）**：实现纯函数模块 `backend/cell_geometry.py` 与 `static/core/cell_geometry.js`（供前端 SVG 与 M11 PDF 导出共享复用），支持全部 5 类朝向（`up`、`down`、`left`、`right`、`diag_up_right`/`diag`）的 `a / b / ab` 精确半格矩形与斜壁四边形切分、白隔线与通道侧徽标锚点计算
- [x] **T3（Coder）**：改造 `static/app.js` `renderMap()`、`static/styles.css`、`static/index.html` 与 `scripts/sync_mobile_assets.py`：新增 `layerBoothCells` 半格精确色块填充（含同格双摊分色与白分隔线、已买斜纹）+ `layerOrderBadges` 通道侧紧凑 `#序号` 徽标，默认去除乱拉引线文字气泡（保留可选「显示文字标签」开关），保留未命中 `exact: false` 橙虚线 + `⚠️估算` 兜底
- [x] **T4（Coder）**：编写单测 `tests/test_m12_cell_highlight.py`（Python/JS 全部 5 类朝向与东7 全部 18 格斜壁几何对齐、同格双摊不重叠与独立 `data-id`、1×/3×/8× 缩放点击校验、未命中降级、严格 CSP 与移动端资产同步），跑通全量测试
- [ ] **T5（Coordinator / Merge）**：由协调者合并至 `test/integration` 并提交 `docs/reviews/phase-m12-review.md` 提审
