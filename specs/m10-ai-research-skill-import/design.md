# 详细设计：唯一标准 AI 调研 Skill + 统一导入复用 & 按钮更名（M10 · `m10-ai-research-skill-import`）

## 1. 分支与独立合入策略
- 实现分支：`feat/m10-ai-research-skill-import`（**从最新 `main` 切出**，不依赖 Phase 2，可独立提审合入 `main`）；
- 评审单：`docs/reviews/phase-m10-review.md`，`reviewed_commit` 填写 `feat/m10-ai-research-skill-import` 分支最新提交 SHA。

## 2. 标准 AI 调研 Skill 设计（`docs/skills/comiket-x-research/SKILL.md`）
仓库内维护唯一标准 Skill（YAML Frontmatter + 清晰步骤 + 严格输出契约）：
- **YAML Frontmatter**：`name: comiket-x-research`、`description: 调研用户 X 关注的 Comiket 参展画师并按偏好分级，导出 Comiket Planner 标准 booths.csv`。
- **核心指令段**：
  1. 收集用户输入：目标届次（默认 `C109`）、用户 X 账号/关注列表来源、偏好说明（喜爱作品/角色、R18 偏好、预算范围、参展日程）；
  2. 调研每个候选画师：核实是否参加目标届次，抓取日程（`1/2/3`）、精确展位号（务必保留 `a`/`b`/`ab`，如 `東1 ア-04ab`、`東7 I-13a`、`西1 ひ-04b`）、社团名、作品/角色、预算（纯数字日元）、`is_wall`、`is_r18`、`menu_ready`、`venue_only`、推文链接（`label|https://x.com/...` 格式，多链接用 ` ; ` 分隔）；
  3. 优先级分级标准：`S`（必去/高热或本命限定）、`A`（优先）、`B`（顺路）、`C`（备选）、`NONE`（暂不去/观望）；
  4. **输出契约（严格对齐 `backend/db.py` `CSV_FIELDS`）**：
     - 必含表头：`day,priority,artist,handle,circle,booth,is_wall,is_r18,menu_ready,venue_only,genre,characters,budget,budget_confirmed,notes,memo,links`（其余可选列如 `id,bought,route_order,hall,map_id,x,y,ax,ay` 留空由 Comiket Planner 服务端自动解析补全）；
     - 编码 UTF-8（不强制 BOM，服务端兼容 UTF-8 / UTF-8-SIG），双引号规范转义逗号与换行；
     - 输出到用户指定的本地文件夹（默认建议 `./comiket-import/booths.csv`），并附上汇总清单供用户复核。

## 3. 后端接口设计（`backend/server.py`）
- 新增只读端点 `GET /api/skills/comiket-x-research`：
  - 读取仓库内 `docs/skills/comiket-x-research/SKILL.md`（若不存在返回 404）；
  - 默认返回 `application/json`：`{"ok": true, "name": "comiket-x-research", "filename": "SKILL.md", "content": "..."}`；
  - 携带 `?download=1` 时返回 `text/markdown; charset=utf-8` + `Content-Disposition: attachment; filename="comiket-x-research-SKILL.md"`；
  - 继续复用既有 `POST /api/booths/import-csv` 作为**唯一导入写入接口**，无需新增第二套导入协议。

## 4. 前端交互改造（`static/index.html`、`static/app.js`、`static/mobile.js`、`static/styles.css`）
1. **按钮更名**：
   - `static/index.html` 顶部 `#btnAddFromX` 文本由 `➕ 从 X 链接添加` → **`➕ 添加摊位`**；
   - 移动端抽屉对应 `[data-drawer-trigger="btnAddFromX"]` 按钮文本同步改为 **`➕ 添加摊位`**；
   - 弹窗标题 `#xModalTitle` 默认改为 **`➕ 添加 / 编辑摊位`**（内部依然完整保留 X 链接自动抓取与手动填写）。
2. **统一「导入 CSV / AI 调研导入」弹窗增强**：
   - 保留现有 `#btnImportCsv` 入口（并在旁边或弹窗内清晰呈现「🤖 AI 调研导入」入口，点开直接展示同一个统一导入弹窗，不再直接先弹出系统文件框导致用户看不到 Skill 指引）：
     - **上半区（🤖 获取 AI 调研 Skill）**：
       - 一行简明说明：「让你的本地 AI（Claude / Gemini / Cursor 等）加载此 Skill 调研你的 X 关注画师，导出标准 CSV 到本地文件夹，再在下方一键导入。」
       - 按钮：`📥 下载 SKILL.md`（直链 `/api/skills/comiket-x-research?download=1`）、`📋 复制 Skill 提示词`（拉取 JSON 后写入剪贴板并 Toast 反馈）。
     - **下半区（📤 选择 CSV 或导出文件夹导入）**：
       - 按钮 A：`📄 选择 CSV 文件`（复用 `#csvFileInput`）；
       - 按钮 B：`📁 选择 AI 输出文件夹`（新增隐藏 `<input type="file" id="csvDirInput" webkitdirectory multiple accept=".csv,text/csv" />`，前端自动筛出文件夹内所有 `.csv` 文件，按表头校验并合并成一个标准 CSV 文本后，直接送入同一套 `pendingCsvImport` → 「➕ 合并追加 / ♻️ 覆盖现有清单」流程）；
       - 预览摘要框展示选中文件名（或文件夹内扫描到的 `.csv` 文件数）与总记录行数。
   - **移动端兼容**：不支持 `webkitdirectory` 的移动浏览器自动隐藏或降级为多选 CSV 文件，保证零报错。

## 5. 风险与边界
- **风险**：不同 CSV 文件若列头顺序不一致，简单按行拼接会错列。
- **缓解**：当用户选文件夹命中多个 `.csv` 文件时，前端按顺序逐个以 `merge` 方式调用现有 `/api/booths/import-csv`（或先在首文件执行 replace、后续文件执行 merge），**天然兼容不同列序的多个 CSV，无需自写脆弱的 CSV 拼接器**！
- **安全**：所有前端展示的文件名、错误消息均走 `escapeHtml()`；严守严格 CSP（零内联 `onclick=`）。
