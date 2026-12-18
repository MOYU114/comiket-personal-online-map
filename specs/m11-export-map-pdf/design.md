# 详细设计：导出 Comiket Web Catalog 风格高清路线图 PDF（M11 · `m11-export-map-pdf`）

## 1. 分支与前置依赖
- 实现分支：`feat/m11-export-map-pdf`（**待 M12 合入 `main` 后，从最新 `main` 切出**；若需基于 M12 提前开发，须在评审单显式注明依赖 `feat/m12-catalog-cell-highlight`）；
- 评审单：`docs/reviews/phase-m11-review.md`，`reviewed_commit` 填写 `feat/m11-export-map-pdf` 分支最新提交 SHA。

## 2. 架构与技术选型（纯服务端 PyMuPDF 矢量合成）
不引入 Playwright / headless Chrome（镜像体积大、Cloud Run 冷启动慢），直接使用仓库已具备的 **PyMuPDF (`fitz`)** 合成高清 PDF：
- 新建模块 `backend/pdf_exporter.py`；
- **底图加载策略**：
  - PyMuPDF 原生支持 `fitz.open(stream=svg_bytes, filetype="svg")` 直接将 `static/maps/{e123,e7,w12}.svg` 作为**真矢量 PDF 页面**嵌入（`page.show_pdf_page(target_rect, svg_pdf_doc, 0)`），零像素锯齿、体积小、100% 复用仓库已有 SVG 资源！
  - **CJK 字体保障（杜绝中日文豆腐块）**：使用 PyMuPDF 内置 `china-s` / `japan` 字体或 `fitz.Font("cjk")`（`pymupdf` 1.26 内置 CJK 支持或容器内安装 `fonts-noto-cjk` 并在 Dockerfile 明确声明 + 单元测试验证中日文文本正常写入），确保中文（画师备注/标题）与日文假名/汉字（`東1 ア-04ab`、`お品書き`）均正确显示。

## 3. 页面布局（Comiket Web Catalog 打印标准）

采用 **B4 横版（`1031.81 × 728.504 pt`，与官方配置图 1:1 比例匹配，打印时可自动缩放至 A4/B4 纸）**：

### 3.1 地图页（每个有已选摊位的展馆 1 页）
- **顶部页眉区（高 ~36pt）**：
  - 左侧：`[C109] 1日目 12/29 · 東1・2・3 馆 规划动线图`
  - 右侧：`入口：東1 ガレリア | 17 摊 | 步行约 620m / 排队约 95分 | 预算 ¥36,500` + 紧凑优先级色块图例（S / A / B / C / 已买）
- **主地图区（占页面剩余完整区域，等比 `fitz.Rect` 嵌入矢量底图）**：
  1. 嵌入 `static/maps/{map_id}.svg` 矢量底图；
  2. **半格色块填色（复用 M12 Python 几何函数）**：按百分比坐标映射到 `map_rect`，用 `page.draw_rect` / `page.draw_polyline(closePath=True)` 精确填充 `a` 半格、`b` 半格、`ab` 整格（含东7斜壁四边形）；同格双摊加白色细分隔线；
  3. **动线绘制**：先画白色 halo（宽 ~3.2pt）再画高对比蓝实线（宽 ~1.6pt），两层每一段均显式传 `Shape.finish(closePath=False)`，避免 PyMuPDF 默认闭合折线；按世界步长沿折线绘制均匀方向箭头，箭头仍是闭合三角形；
  4. **纯 `#序号` 标号**：在每个摊位朝向通道侧绘制紧凑彩色圆角数字标（直径 ~9–11pt，白字加粗 + 白描边），**不画任何文字气泡与引线**，保证密集区打印零重叠；
  5. 入口位置绘制绿色 `入口` 小标。

### 3.2 清单附页（紧跟在当日地图页之后的顺序清单表）
- 按 `route["steps"]` 严格以 `#1, #2, #3...` 排序（若跨馆则在对应位置插入醒目的浅黄底跨馆分隔行 `🚶 跨馆移动：...`）；
- 表格字段：`□`（手写打卡框）| `#` | `展位号(含a/b)` | `级/档` | `画师 / 社团` | `领域 + 角色` | `ETA` | `预算(¥)` | `备注/备忘`；
- 超出一页自动换页并重复表头，页脚标注 `第 X / Y 页 · Comiket Planner`。

### 3.3 `w3` 企业摊处理
- 若当日包含 `w3`（西3・4 企业摊，无细格地图），不生成空白馆图页，直接在其所属日程的顺序清单表中完整列出并标注 `🏢 企业摊（西3/4）`。

## 4. API 与前端集成
- **后端接口（`backend/server.py`）**：
  - `GET /api/export/pdf?day=1&mode=smart&ticket=early&entry_1=e1_galleria`（`day=0` 表示导出全部有选中摊位的日程，默认按当前视图日程）；
  - 校验登录鉴权（沿用现有 `require_user` Cookie 鉴权）；
  - 若选中日程无任何已选摊位，返回 `400 JSON {"error": "当前日程暂无已选摊位可导出"}`（前端 Toast 友好提示）；
  - 成功返回 `200 application/pdf` + `Content-Disposition: attachment; filename="Comiket_{event}_Day{day}_Route.pdf"` + 安全响应头（`X-Content-Type-Options: nosniff`、`Cache-Control: no-store`）。
- **前端改造（`static/index.html`、`static/app.js`、`static/mobile.js`）**：
  - 顶部 `#btnExportMd` 替换为 `#btnExportPdf`（文案 **`📄 导出路线图 PDF`**），手机抽屉同步更新；
  - 点击后弹出精简确认弹窗（选择「导出当前日程 PDF」或「导出全日程合集 PDF」），确认后通过 `fetch` 拉取 Blob 触发下载（可优雅展示加载态与空日程错误 Toast，不直接裸跳转导致白页报错）。

## 5. 依赖与环境检查
- `requirements-cloud.txt` 与 `Dockerfile` 需确认包含 `pymupdf`（当前用于开发脚本，上线至 Cloud Run 执行 PDF 导出必须将其纳入 `requirements-cloud.txt` 并在 Dockerfile 确认 CJK 字体可用！）。
- **风险与缓解**：单次导出 SVG→PDF 转换对 3 张底图约需 0.4–0.8s，在 `pdf_exporter.py` 中对 `static/maps/{e123,e7,w12}.svg` 解析后的只读底图 PDF 字节做进程级内存缓存，后续每次导出耗时降至 **< 100ms**。
