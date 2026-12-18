# 测试计划与实测记录（M11 · `m11-export-map-pdf`）

## 1. 测试计划
1. **PDF 导出结构与内容单测（`tests/test_m11_pdf_export.py`）**：
   - 未登录访问 `GET /api/export/pdf` 返回 `401`；
   - 无已选摊位日程访问返回 `400` JSON 提示；
   - 正常多馆日程（含 `e123` + `e7` + `a/b/ab` + 跨馆）返回 `200 application/pdf`，以 `%PDF-` 开头；
   - 用 PyMuPDF 打开返回的 PDF 字节流：
     - 断言包含「有选展馆地图页 + 顺序清单附页」；
     - 断言清单页可提取出对应 `#1`、`#2`、展位号（含 `a/b`）、中日文画师名与跨馆提示，且无乱码/异常；
     - 断言导出耗时在底图缓存预热后 `< 0.5s`。
2. **前端入口与 CSP 校验**：
   - 断言 `static/index.html` 顶栏与手机抽屉均已替换为 `📄 导出路线图 PDF`，零内联 `onclick=`；
   - 断言旧 `/api/export/markdown` 接口仍保持向后兼容、旧回归测试全部通过。
3. **部署依赖校验**：
   - 断言 `requirements-cloud.txt` 包含 `pymupdf`，避免线上 Cloud Run 导入 `fitz` 报 `ModuleNotFoundError`。

## 2. 实测记录
- **Spec 定稿时间**：`2026-12-18 23:02 +08:00`（Planner）
- **实现验证记录**：待实现 Agent 在 `feat/m11-export-map-pdf` 分支完成开发与全量测试后补充。
