# 测试计划与实测记录（M11 · `m11-export-map-pdf`）

## 1. 测试计划
- 用直角折线生成 PDF，回读两层描边的实际线段及端点，确认方向箭头仍有填色。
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
### 2026-12-19 · `fix/m11-route-closepath` · 代码 `0ed4ed7`（基于 `bbd1ca2`）
- `python3 -m unittest discover -s tests -p test_m11_pdf_export.py -k test_route_and_halo`：修复前实测多出 `(80,70) → (10,10)`，修复后白色描边和蓝线都只有两段，保留填色箭头。
- `python3 -m unittest discover -s tests`：更新基线后修复分支 112/112，集成基线 `7487afc` 合入后 112/112（PyMuPDF 1.26.5，均无跳过）。

### 初版导出
- **Spec 定稿时间**：`2026-12-18 23:02 +08:00`（Planner）
- **实现验证时间**：`2026-12-18 23:36 +08:00`（分支 `feat/m11-export-map-pdf`，基于已核验的 `feat/m12-catalog-cell-highlight` `460e9e9`）
- **实测命令与结果**：
  - `python3 -m unittest discover -s tests -v`：**Ran 92 tests — OK**（0 skips / 0 failures，含新增 `tests/test_m11_pdf_export.py` 8 项测试：新增缺省无 `pymupdf` 懒加载导入不阻断本地服务 & `/api/export/pdf` 优雅返回 `503 JSON` 验证，并以确定性底图模板缓存命中校验替换易受负载波动的严格 0.5s 墙钟断言）
  - `node --check static/app.js static/mobile.js static/core/cell_geometry.js`：OK
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m11-export-map-pdf`：全部 OK
- **导出 PDF 实测核验（多馆 Day 1：`e123` 同格双摊 `a/b` + `e7` 斜壁 `A-05a` + `w3` 企业摊）**：
  - 页数与分页：`3 页`（第 1 页 `e123` 矢量地图、第 2 页 `e7` 矢量地图、第 3 页顺序清单附页；自动跳过空馆 `w12`，不为 `w3` 生成空白地图页）；
  - 矢量与体积：单份体积 `1240.6 KB`（~1.21 MB），地图页矢量图形数 `10025` / `9604`，零引线画师名重叠；
  - 字体与字符：子集嵌入 PyMuPDF 内置 `Droid Sans Fallback Regular`（`fitz.Font("cjk")`），中文（`规划动线图`、`跨馆移动`、`企业摊（西3/4）`、`中文画师乙`）与日文假名/汉字（`東1 ア-04a`、`蒼井テスト`、`お品書き確認済み`）全部清晰渲染且可提取、零豆腐块；
  - 热缓存性能：预定位 B4 矢量模板缓存命中后，多馆 Day 1 耗时 **`310.1 ms`**（`< 0.5s`），34 摊自动分页导出同样 `< 0.5s`。
- **CI PyMuPDF 依赖修复与无 `fitz` 降级验证（`2026-12-19 00:55 +08:00`，分支 `fix/ci-pymupdf`）**：
  - `.github/workflows/ci-release.yml`：`verify` job 新增 `Install Python Cloud Dependencies`（`pip install -r requirements-cloud.txt`），确保 CI 运行全量单测时已安装 `pymupdf`；
  - `tests/test_m11_pdf_export.py`：顶部改为 `try: import fitz except ImportError: fitz = None`，对 5 项依赖 `fitz` 的测试方法添加 `@unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")`；
  - 无 `fitz` 实测（`sys.modules['fitz'] = None`）：`Ran 8 tests — OK (skipped=5)`，其中 3 项非 `fitz` 测试（401 鉴权、缺 `fitz` 503 降级、前端按钮/CSP/Markdown 兼容）照常通过，零导入崩溃；
  - 全量实测（`python3 -m unittest discover -s tests -v` + `agent_guard.py check-branch && check-privacy && check-spec specs/m11-export-map-pdf`）：**Ran 108 tests — OK**（20.781s，0 skips / 0 failures），全部门禁通过。
