# 测试计划与实测记录（M10 · `m10-ai-research-skill-import`）

## 1. 测试计划
1. **Skill 契约与隐私校验**：
   - 校验 `docs/skills/comiket-x-research/SKILL.md` 存在且含标准 YAML Frontmatter；
   - 校验 Skill 文档中声明的 CSV 核心字段与 `backend/db.py` `CSV_FIELDS` 一致；
   - 校验 Skill 文档不含任何真实邮箱、真实私有 Sheet ID 或密钥。
2. **后端 Skill 接口校验**：
   - `GET /api/skills/comiket-x-research` 返回 200 JSON 且含非空 `content`；
   - `GET /api/skills/comiket-x-research?download=1` 返回 `Content-Disposition: attachment` 与完整 Markdown 内容。
3. **端到端 CSV 导入兼容性校验**：
   - 使用符合该 Skill 输出规范的样例 CSV（含 `東1 ア-04ab`、`東7 I-13a`、`西1 ひ-04b`、无坐标列、仅业务字段）调用 `POST /api/booths/import-csv`，验证自动坐标解析、合并/覆盖模式、保留已有 `bought` 状态全部正确。
4. **前端 UI 与严格 CSP 校验**：
   - 断言 `static/index.html` 中 `#btnAddFromX` 与移动端抽屉按钮文案均为 `➕ 添加摊位`；
   - 断言导入弹窗包含 Skill 下载/复制按钮与文件夹/文件导入控件，零内联 `onclick=`；
   - `node --check static/app.js` 与 `python3 -m unittest discover -s tests -v` 全绿。

## 2. 实测记录
- **Spec 定稿时间**：`2026-12-18 23:02 +08:00`（Planner）
- **实现分支**：`feat/m10-ai-research-skill-import`（基于 `origin/main` `c1d5117`）
- **实测时间**：`2026-12-18 23:28 +08:00`（`m10-importer`）
- **测试命令与结果**：
  - `python3 -m unittest discover -s tests -v`：**Ran 86 tests — OK**（含新增 `tests/test_m10_skill_import.py` 7 项测试全绿，0 失败 / 0 跳过）
  - `node --check static/app.js static/mobile.js`：exit 0
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m10-ai-research-skill-import`：全部 `[agent_guard] OK`
- **新增回归用例（`tests/test_m10_skill_import.py`）**：
  1. `test_skill_file_exists_with_valid_frontmatter`：校验 `docs/skills/comiket-x-research/SKILL.md` 存在且具备合法 YAML Frontmatter；
  2. `test_skill_csv_headers_match_backend_csv_fields`：校验核心 17 列、完整 33 列与 `backend/db.py` `CSV_FIELDS` 100% 对齐，且内置占位样例 CSV 可无错解析；
  3. `test_skill_privacy_and_dockerfile_inclusion`：校验 Skill 文档零真实邮箱/Sheet ID/密钥，且 `Dockerfile` 包含 `COPY docs/skills ./docs/skills`；
  4. `test_get_skill_json_download_text_and_404`：校验 `GET /api/skills/comiket-x-research` 默认 JSON、`?download=1` 附件下载头、`?format=text` 纯文本与文件缺失 404 及安全响应头；
  5. `test_e2e_skill_csv_import_replace_merge_coords_and_bought_preservation`：使用 Skill 样例 CSV（含 `東1 ア-04ab`、`東7 I-13a`、`西1 ひ-04b`、无坐标列）经 `POST /api/booths/import-csv` 验证覆盖导入、CAD 官方坐标自动解析、以及不同列序多文件合并导入保留已有 `bought` 状态；
  6. `test_button_rename_and_unified_import_modal_markup`：校验 PC 顶部栏与移动端抽屉按钮均更名为 `➕ 添加摊位`、弹窗包含 AI Skill 下载/复制及 CSV 单文件/文件夹控件；
  7. `test_strict_csp_zero_inline_event_handlers_and_js_syntax`：校验严格 CSP 零内联事件处理与 `node --check` 语法无误。
