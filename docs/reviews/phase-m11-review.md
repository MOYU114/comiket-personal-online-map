---
phase: phase-m11
specs:
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: b2992f820d29760b071c3a9b7c9d1f558a0f40e9
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:55:00+08:00
---

# Phase M11 评审单（Comiket Web Catalog 风格矢量路线图 PDF 导出）

> **依赖声明**：本功能复用 `backend/cell_geometry.py`（M12，`phase-m12` 已由 jing 签发并合入 `main`）的半格几何与配色契约（零重复实现）。同时与 `phase-m10`（待 Claude 复核，`FIXED_READY_FOR_REVERIFY`）在 `static/index.html` 的顶栏/抽屉按钮区相邻修改：先合入 `phase-m10` 再合入本单可避免冲突；若本单先合入，`phase-m10` 需再同步一次 `main`。

## 提审范围（`feat/m11-export-map-pdf` `b2992f8`，相对 `main` `3334b68` 的 diff 仅含 M11 改动）
1. **`backend/pdf_exporter.py`**：纯 Python + PyMuPDF 矢量 PDF 生成器：官方矢量地图底图 + M12 `a/b/ab` 半格填充 + 带白色描边与方向箭头的路线折线 + 紧凑 `#序号` 徽章（无重叠画师标注）+ 页眉/图例 + 编号摊位清单与跨馆转场行 + 自动分页；内嵌 CJK 字体，无豆腐块。
2. **`backend/server.py`**：新增 `GET /api/export/pdf`（`application/pdf`，空日 400，保留 `/api/export/markdown`）；**PyMuPDF 惰性导入**，缺依赖时 `import backend.server` 不受影响，`/api/export/pdf` 返回 503 JSON 提示安装。
3. **`requirements-cloud.txt` / `Dockerfile`**：加入 `pymupdf>=1.24.0`，兼容 `python:3.12-slim`。
4. **`static/index.html` / `static/app.js`**：PC 顶栏与移动端抽屉 `📋 导出 Obsidian MD` 替换为 `📄 导出路线图 PDF`（`btnExportPdf`）；零内联 `onclick=`。
5. **`tests/test_m11_pdf_export.py`** 与 `specs/m11-export-map-pdf/{roadmap,testing}.md`。

## 同步说明（integrator）
- 独立 Verifier 已验证 `aa018c4`（92/92；PDF 可在 PyMuPDF 中打开、约 1 万矢量绘制/页、0 位图、CJK 字体已内嵌、0 个 U+FFFD；Verifier 提出的「墙钟断言易抖」「顶层硬依赖 fitz」两项阻塞已在 `aa018c4` 修复）。
- integrator 在其上追加 `e942b84`（把 `index.html` / `app.js` 残留「➕ 从 X 链接添加」统一为「➕ 添加摊位」），随后以**普通合并（无强推）**把 `main` `3334b68` 同步进分支得到 `b2992f8`：`static/app.js` 空态块冲突取 `main`（autofill）版本，因此本分支最终 **不再改动 `renderList()` 空态**，仅保留 `static/index.html` 中的按钮更名与 PDF 按钮；其余无改动。
- 分支 `feat/m11-export-map-pdf` 的作者为 `m11-pdf-export`，本单未对其强推。

## 测试同步摘要（详见 `specs/m11-export-map-pdf/testing.md`）
- 功能分支 `feat/m11-export-map-pdf`（`b2992f8`，含 `main` `3334b68`）：`python3 -m unittest discover -s tests` → **97 / 97 OK**
- `node --check static/app.js static/mobile.js static/core/cell_geometry.js`：OK
- `python3 scripts/agent_guard.py check-privacy` / `check-spec specs/m11-export-map-pdf`：OK
- 集成分支 `test/integration`（合入后）：`python3 -m unittest discover -s tests` → **104 / 104 OK**

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
