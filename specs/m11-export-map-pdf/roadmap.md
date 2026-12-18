# Task Roadmap（M11 · `m11-export-map-pdf`）

- [x] `fix/m11-route-closepath`：取消动线及描边的隐式闭合，回读 PDF 验证转弯路线没有首尾连线。

> **角色分工**：本 Spec 由 Planner 定稿；代码实现、单测编写与提审由实现 Agent 在 M12 合入 `main` 后，从最新 `main` 切出 `feat/m11-export-map-pdf` 分支完成。

- [x] **T0（Planner）**：完成 Web Catalog 打印排版方案设计与 `specs/m11-export-map-pdf/` 四件套定稿
- [x] **T1（Coder）**：实现 `backend/pdf_exporter.py`（基于 PyMuPDF 预定位 B4 矢量底图缓存 + 直接复用 M12 `backend/cell_geometry.py` `a/b/ab` 半格填色与配色 + 白色 halo 动线与方向箭头 + `facing_aisle` 纯 `#序号` 标号与防碰撞 + 下方/附页顺序清单表与跨馆行 + 内置 CJK 字体子集嵌入）
- [x] **T2（Coder）**：在 `backend/server.py` 接入 `GET /api/export/pdf`（鉴权 401、空日程 400、下载响应头与 `Cache-Control: no-store`，保留 `/api/export/markdown` 向后兼容），并在 `requirements-cloud.txt` / `Dockerfile` 补齐 `pymupdf>=1.24.0` 与 CJK 字体运行依赖说明
- [x] **T3（Coder）**：替换 `static/index.html`、`static/app.js` 中顶栏与手机抽屉按钮为 `📄 导出路线图 PDF`（`#btnExportPdf` + `data-drawer-trigger="btnExportPdf"`），接入当前日程 / 全日程 PDF 导出弹窗、加载态与错误 Toast（严格 CSP 零内联 `onclick=`，保留后端 `/api/export/markdown` 兼容）
- [x] **T4（Coder）**：编写单测 `tests/test_m11_pdf_export.py`（8 项测试：鉴权 401、空/非法日程 400、多馆矢量地图 + 无画师名气泡 + 顺序清单中日文文本 + 跨馆行 + `w3` 企业摊、全日程跳空日、34 摊自动分页 + 确定性底图模板缓存命中、无 `pymupdf` 懒加载导入不阻断本地服务 & `/api/export/pdf` 返回 `503 JSON`、前端按钮替换/CSP/JS 语法/旧 MD 兼容/`pymupdf` 依赖、直接复用 M12 `cell_geometry` 与 `exact=False` 降级），全量 92 项单测全绿
- [ ] **T5（Integrator / Coder）**：经 `@verifier` 独立核验后合并至 `test/integration` 并在同一次推送中提交 `docs/reviews/phase-m11-review.md`（`reviewed_commit` 填 `feat/m11-export-map-pdf` 分支最新提交，并显式注明依赖 `feat/m12-catalog-cell-highlight`）
