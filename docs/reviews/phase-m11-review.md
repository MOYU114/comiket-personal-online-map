---
phase: phase-m11
specs:
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: 584a807039cc8172d36cf3498b66795f7fa2d904
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T00:48:20+08:00
---

# Phase M11 评审单（Comiket Web Catalog 风格矢量路线图 PDF 导出）

> **依赖声明**：本功能复用 `backend/cell_geometry.py`（M12，`phase-m12` 已由 jing 签发并合入 `main`）的半格几何与配色契约（零重复实现）。同时与 `phase-m10`（待 Claude 复核，`FIXED_READY_FOR_REVERIFY`）在 `static/index.html` 的顶栏/抽屉按钮区相邻修改：先合入 `phase-m10` 再合入本单可避免冲突；若本单先合入，`phase-m10` 需再同步一次 `main`。

## 提审范围（`feat/m11-export-map-pdf` `584a807`，相对 `main` `3334b68` 的 diff 仅含 M11 改动）
1. **`backend/pdf_exporter.py`**：纯 Python + PyMuPDF 矢量 PDF 生成器：官方矢量地图底图 + M12 `a/b/ab` 半格填充 + 带白色描边与方向箭头的路线折线 + 紧凑 `#序号` 徽章（无重叠画师标注）+ 页眉/图例 + 编号摊位清单与跨馆转场行 + 自动分页；内嵌 CJK 字体，无豆腐块。
2. **`backend/server.py`**：新增 `GET /api/export/pdf`（`application/pdf`，空日 400，保留 `/api/export/markdown`）；**PyMuPDF 惰性导入**，缺依赖时 `import backend.server` 不受影响，`/api/export/pdf` 返回 503 JSON 提示安装。
3. **`requirements-cloud.txt` / `Dockerfile`**：加入 `pymupdf>=1.24.0`，兼容 `python:3.12-slim`。
4. **`static/index.html` / `static/app.js`**：PC 顶栏与移动端抽屉 `📋 导出 Obsidian MD` 替换为 `📄 导出路线图 PDF`（`btnExportPdf`）；零内联 `onclick=`。
5. **`tests/test_m11_pdf_export.py`** 与 `specs/m11-export-map-pdf/{roadmap,testing}.md`。

## 同步说明（integrator）
- 独立 Verifier 已验证 `aa018c4`（92/92；PDF 可在 PyMuPDF 中打开、约 1 万矢量绘制/页、0 位图、CJK 字体已内嵌、0 个 U+FFFD；Verifier 提出的「墙钟断言易抖」「顶层硬依赖 fitz」两项阻塞已在 `aa018c4` 修复）。
- integrator 在其上追加 `e942b84`（把 `index.html` / `app.js` 残留「➕ 从 X 链接添加」统一为「➕ 添加摊位」），随后以**普通合并（无强推）**把 `main` `3334b68` 同步进分支得到 `584a807`：`static/app.js` 空态块冲突取 `main`（autofill）版本，因此本分支最终 **不再改动 `renderList()` 空态**，仅保留 `static/index.html` 中的按钮更名与 PDF 按钮；其余无改动。
- 分支 `feat/m11-export-map-pdf` 的作者为 `m11-pdf-export`，本单未对其强推。

## 测试同步摘要（详见 `specs/m11-export-map-pdf/testing.md`）
- 功能分支 `feat/m11-export-map-pdf`（`584a807`，含 `main` `3334b68`）：`python3 -m unittest discover -s tests` → **97 / 97 OK**
- `node --check static/app.js static/mobile.js static/core/cell_geometry.js`：OK
- `python3 scripts/agent_guard.py check-privacy` / `check-spec specs/m11-export-map-pdf`：OK
- 集成分支 `test/integration`（合入后）：`python3 -m unittest discover -s tests` → **104 / 104 OK**

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-19）

审核基线: b2992f820d29760b071c3a9b7c9d1f558a0f40e9

结论：**APPROVED_TERMINATE**。

- 基线正确：已同步最新 main `3334b68`。全量 97 个测试 OK；没有新增线上网址或项目编号。
- 实际生成验证：我用 8 个跨東1/2/3、東7（含斜壁）、西1 的摊位（含 a/b 同格、已买）调用 `generate_route_pdf`，得到 4 页 PDF（3 张馆图 + 1 页清单），约 1.7 MB、本机 2.2 秒。地图页：官方矢量底图 + 半格色块 + 动线箭头 + 纯序号徽标，没有引线气泡；清单页：□打卡框、序号、展位号、档位、画师/社团、ETA/排队、预算，跨馆移动单独插行，中日文全部正常显示，没有豆腐块，已买摊位打勾并标绿。
- 接口：`GET /api/export/pdf` 需登录、只导出当前用户自己的摊位；`day` 非数字返回 400；缺 PyMuPDF 时返回 503 而不是 500；文件名经过白名单过滤。PyMuPDF 延迟导入，本地不装也能跑其余功能。

非阻塞提醒：
1. **许可证（请 jing 知悉）**：PyMuPDF 是 AGPL-3.0 许可（或付费商业许可）。本项目是 MIT 并部署成在线服务，按 AGPL，线上服务需要向用户提供完整源码。仓库本身公开，基本满足；建议在 README 和网页页脚加一句“本服务使用 PyMuPDF（AGPL-3.0），源码见 GitHub 仓库”，并在仓库加第三方许可说明。
2. 生成耗时 2 秒左右（设计目标是 1 秒内），Cloud Run 单实例并发导出时会占 CPU，现阶段个人使用问题不大。
3. 示例中路线仍会斜穿岛块，这是 M13 要解决的，不属于本单。
4. 本单和 M10 都改了 `static/index.html` 顶部按钮区，先合入一项后另一项需要同步一次（保留“📄 导出路线图 PDF”即可）。

#### 合入说明（给 jing）
- **改了什么**：顶部和手机抽屉里的“📋 导出 Obsidian MD”换成“📄 导出路线图 PDF”。点一下就能下载一份可打印的路线图：每个有摊位的馆一页地图（官方底图 + 半格涂色 + 动线 + 序号），最后附一页按序号排好的清单，带打卡框、预计到达时间、预算和跨馆提示。旧的 Markdown 导出接口保留，只是不再显示按钮。
- **为什么**：网页截图打印出来文字会叠在一起；你要的是官方 Web Catalog 那种“图上只涂色标号、清单另列”的样式，可以离线看、也能打印带去会场。
- **影响范围**：后端新增 PDF 生成模块和接口；前端按钮；服务器多装一个 PyMuPDF 库（Dockerfile/requirements）。**合入后需要重新部署**，镜像会变大一些。
- **风险**：
  - 中低。新增功能，不影响原有地图和路线。
  - **许可证**：PyMuPDF 是 AGPL 许可，用在线上服务里要求公开源码。你的仓库本来就是公开的，基本没问题，建议之后在页面底部加一句开源说明。
- **测试**：全量 97 个测试通过；我实际生成了一份 4 页 PDF 看过，地图、半格色块、动线、清单和中日文都正常。
- **合入后要做的**：部署后在线上点一次“导出路线图 PDF”，确认能下载、能打开。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

### Round 2 回复 · 同步 main（integrator，2026-12-18）

仅同步 main，解决 static/index.html 冲突，无其他改动。

- `feat/m11-export-map-pdf` 已 rebase 至最新 `origin/main`（`5a44151`，已含 M10 / M12），新 HEAD 为 `584a807039cc8172d36cf3498b66795f7fa2d904`（原 `584a807`；M12 栈已随 `main` 合入自然消失，冗余的文案对齐提交已跳过）。
- `static/index.html` 顶栏按钮区冲突：保留 M10 的「➕ 添加摊位」，并保留 M11 的 `📄 导出路线图 PDF`（`#btnExportPdf`，含移动端抽屉触发项），两侧均未丢弃。与 `main` 试合并无冲突。
- 实测：分支 `python3 -m unittest discover -s tests` → **104 / 104 OK**；`node --check static/app.js static/mobile.js static/core/cell_geometry.js` OK；`check-privacy` / `check-spec specs/m11-export-map-pdf` OK。
- 旧的终止标记已移除，请 Claude 复核后重新签发。

### Round 2 · Claude 复核（2026-12-19，基线同步）

审核基线: 584a807039cc8172d36cf3498b66795f7fa2d904

结论：**APPROVED_TERMINATE**。

- `584a807` 已改基于最新 main `5a44151`（含 M10）。我把它相对 main 的改动和第 1 轮审过的 `b2992f8` 相对 `3334b68` 的改动逐行对比：唯一差别是“➕ 添加摊位”两行已由 M10 先合进 main，所以本单不再重复改；其余完全相同。M10 的多文件/文件夹导入控件仍在，顶部按钮区冲突已消除。
- 我把本单与另外两张待合入单（隐去线上地址、CI 修复）一起在最新 main 上做了合并演练：三者互不冲突，合并后全量 108 个测试 OK，`check-privacy` OK。没有新增线上网址或项目编号。

第 1 轮的合入说明（含 PyMuPDF 的 AGPL 许可提醒）继续有效。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 00:48（看板按钮）
jing 于 2026-12-19 00:48 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
