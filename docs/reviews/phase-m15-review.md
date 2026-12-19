---
phase: phase-m15
specs:
  - specs/m15-map-first-editing
branch: feat/m15-map-first-editing
reviewed_commit: 4449a7cd08ad2badd4e9d9acaa5b8601f8a5e724
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
spec_partial: false
docs_exempt: ""
release_revision: ""
release_url: ""
updated_at: 2026-12-19T09:06:03+08:00
---

# Phase M15 评审单（以地图为主的编辑：点地图添加、地图卡片、框选批量）

## 提审范围
Antigravity 在 `98df70c` 实现 M15（未单独提交评审单）。jing 要求 Claude 直接处理依赖冲突，因此由 Claude 建立本评审单、同步最新 main 与已通过的 M18 / M16，并完成审查。

- `static/core/map_editor.js`：格子空间索引、点击命中（4,701 格 / 9,402 半格）、两级 LOD 格线；
- `static/app.js` / `static/mobile.js` / `static/index.html` / `static/styles.css` / `static/mobile.css`：拖动 / 点地图添加 / 框选三种模式，地图卡片（优先级、已买、加入或移出路线、调序、编辑、删除），批量工具条，手机端浮动按钮；
- `backend/coords.py` / `backend/server.py`：`GET /api/booth-cells?map_id=&event=`（按分图返回格子与岛块外框，支持 gzip）；`POST /api/booths/batch` 新增按 `booth_ids` 的定向批量操作；`static/core/data_provider.js` 离线同等实现；
- `tests/test_m15_map_first_editing.py`。

### Round 1 · Claude 审查 + 代为同步（2026-12-19）

审核基线: 4449a7cd08ad2badd4e9d9acaa5b8601f8a5e724

结论：**APPROVED_TERMINATE**。

**Claude 代为处理的部分（jing 要求）：**
1. 合入 M16 分支 `b15da28`（已包含最新 main 与 M18）。冲突处理：
   - `/api/booth-cells`：M18 与 M15 各实现了一个同名接口。统一保留 M15 的版本（返回 `cells` + `islands`，可按分图），M18 前端只读 `cells`，兼容；并给 `event` 参数加了白名单校验（非法值返回 400）。
   - `docs/api.md`、`docs/design/architecture.md`：各条目都保留。
   - `static/styles.css`：M16 的规划设置样式与 M15 的地图编辑样式都保留。
2. **合并后发现并修复一个自动合并没报冲突的 bug**：M15 与 M18 在 `static/app.js` 里各定义了一个 `ensureBoothCellsLoaded`，后者会覆盖前者，导致地图格线和点地图添加失效。已把 M18 那个改名为 `ensureParserBoothCellsLoaded`。已检查 `app.js`、`mobile.js` 与 `static/core/*.js` 再无同名函数。
3. **安全修正**：定向批量操作（设优先级、已买、加入 / 移出路线）在 `booth_ids` 为空时原本会作用于该用户的全部摊位。现在服务端与离线端都要求必须选中摊位，否则报错；补了测试。

**审查结论：**
- 权限：批量与卡片操作都限定在当前用户；`map_id` 有白名单。
- 前端：悬停提示与卡片内容都经过 `escapeHtml`。
- 浏览器实测（本地起服务）：切到“点地图添加”，放大后点一个空格，弹出“地图点选添加：東2 ノ-23b”，展位号、日期、坐标自动填好；同一弹窗里粘贴识别（M18）和热度档位（M16）都正常；控制台无报错。
- 测试：全量 154 个 OK（装 / 不装 PyMuPDF）；M13 前后端寻路一致；前端 JS 语法 OK；页面无重复 id；`check-privacy` OK；文档门禁通过。

非阻塞：
1. 缩放很小时点地图不会添加（只显示岛块轮廓），需要先放大。建议在提示条里写“放大后点格子”。
2. roadmap 里“拖动序号调序”标为待确认，未做；其余已完成，所以合入时会归档 M15。

**合入顺序：本单包含 M18 与 M16，请按 M18 → M16 → M15 的顺序合入。**

#### 合入说明（给 jing）
- **改了什么**：地图上多了“拖动 / 点地图添加 / 框选”三个模式。点地图添加：放大后点一个空格子，自动弹出添加窗口并填好展位号；点已有摊位弹出卡片，可以直接改优先级、标已买、加入或移出路线、调顺序、编辑、删除。框选：拖一个框选中多个摊位，一次性改优先级或标已买。手机上右下角有模式按钮。
- **为什么**：摊位以地图为主来加和改，比填表快，也是“手动导入为主”的第二步。
- **影响范围**：地图交互、添加摊位弹窗、批量接口、离线安卓版。**合入后需要重新部署**（看板自动触发）。
- **风险**：中。前端改动大；我在浏览器里实际点过，并修了一个合并后才出现的问题。
- **测试**：154 个测试全过。
- **合入后要做的**：部署后在手机和电脑上各试一次：放大地图、点空格添加、框选几个摊位改优先级。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 09:06（看板按钮）
jing 于 2026-12-19 09:06 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
