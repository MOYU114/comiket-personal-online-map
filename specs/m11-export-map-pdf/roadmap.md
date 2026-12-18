# Task Roadmap（M11 · `m11-export-map-pdf`）

> **角色分工**：本 Spec 由 Planner 定稿；代码实现、单测编写与提审由实现 Agent 在 M12 合入 `main` 后，从最新 `main` 切出 `feat/m11-export-map-pdf` 分支完成。

- [x] **T0（Planner）**：完成 Web Catalog 打印排版方案设计与 `specs/m11-export-map-pdf/` 四件套定稿
- [ ] **T1（Coder）**：实现 `backend/pdf_exporter.py`（基于 PyMuPDF 矢量底图缓存 + 复用 M12 `a/b/ab` 半格填色 + 动线箭头 + 纯 `#序号` 标号 + 下方/附页顺序清单表 + CJK 字体渲染）
- [ ] **T2（Coder）**：在 `backend/server.py` 接入 `GET /api/export/pdf`（鉴权、空日程 400 处理、下载响应头），并在 `requirements-cloud.txt` / `Dockerfile` 补齐 `pymupdf` 与 CJK 字体运行依赖
- [ ] **T3（Coder）**：替换 `static/index.html`、`static/app.js`、`static/mobile.js` 中顶栏与抽屉按钮为 `📄 导出路线图 PDF`，接入当前日程 / 全日程 PDF 导出与错误提示（严格 CSP，保留后端 `/api/export/markdown` 兼容）
- [ ] **T4（Coder）**：编写单测 `tests/test_m11_pdf_export.py`（校验有效 `%PDF-` 输出、页数与有选展馆匹配、无引线气泡/含清单中日文文本、空日程 400、鉴权拦截 401、CSP 与 JS 语法），跑通全量测试
- [ ] **T5（Coder）**：更新本目录 `testing.md`（附导出 PDF 实测页数与视觉核验记录），合并至 `test/integration` 并在同一次推送中提交 `docs/reviews/phase-m11-review.md`（`reviewed_commit` 填 `feat/m11-export-map-pdf` 分支最新提交）
