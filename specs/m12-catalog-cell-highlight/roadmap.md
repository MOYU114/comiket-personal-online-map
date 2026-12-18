# Task Roadmap（M12 · `m12-catalog-cell-highlight`）

> **角色分工**：本 Spec 由 Planner 定稿；代码实现、单测编写与提审由实现 Agent 在 `phase-2` 合入 `main` 后，从最新 `main` 切出 `feat/m12-catalog-cell-highlight` 分支完成。

- [x] **T0（Planner）**：完成 Comiket Web Catalog 风格调研与 `specs/m12-catalog-cell-highlight/` 四件套定稿
- [ ] **T1（Coder）**：在 `backend/db.py`（及 `static/core/coords.js`）透传 `cell_bbox`、`space_half`、`cell_dir`、`facing_aisle`（含东7斜壁四顶点支撑）
- [ ] **T2（Coder）**：实现纯函数模块 `static/core/cell_geometry.js`（以及 Python 侧对等函数，供 M11 PDF 导出复用），支持 5 类朝向的 `a / b / ab` 精确半格矩形与斜壁多边形切分
- [ ] **T3（Coder）**：改造 `static/app.js` `renderMap()` 与 `static/styles.css`：新增 `layerBoothCells` 半格精确色块填充（含同格双摊分色与白分隔线）+ `layerOrderBadges` 通道侧紧凑 `#序号` 徽标，去除默认乱拉引线的文字气泡，保留未命中估算位置虚线兜底
- [ ] **T4（Coder）**：编写单测 `tests/test_m12_catalog_cells.py`（5 类朝向半格几何断言、同格双摊不重叠与独立 `data-id`、未命中降级、严格 CSP 与 JS 语法检查），跑通全量测试
- [ ] **T5（Coder）**：更新本目录 `testing.md`（附 PC/手机 1× 与 4× 实测对比），合并至 `test/integration` 并在同一次推送中提交 `docs/reviews/phase-m12-review.md`（`reviewed_commit` 填 `feat/m12-catalog-cell-highlight` 分支最新提交）
