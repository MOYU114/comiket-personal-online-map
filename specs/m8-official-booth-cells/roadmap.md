# M8 · 官方 PDF 摊位格精确建模与 a/b 半格拆分 — Task Roadmap

- [x] Spec 四件套落盘（`specs/m8-official-booth-cells/`）与 C109 三张官方 B4 PDF 矢量结构测绘
- [x] 编写 `scripts/build_booth_cells.py` 并生成 `data/booth_cells_C109.json`（4,701 格全量提取）
- [x] 改造 `backend/coords.py` 为查表 + `a/b/ab` 精准定位 + 降级 `exact: False` 估算
- [x] 联动 `backend/db.py` 与前端 `static/app.js` / `static/styles.css` 展示“估算位置”标注
- [x] 编写 `scripts/verify_booth_cells.py`（全量格数核对 + 半格包含抽检 + 旧公式误差对比报告）
- [x] 编写全面单元测试 `tests/test_booth_cells.py` 并更新旧坐标回归断言
- [x] 运行全量回归测试、更新 `testing.md` 并推送 `feat/m8-official-booth-cells`
