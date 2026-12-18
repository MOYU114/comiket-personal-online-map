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
- **实现验证记录**：待实现 Agent 在 `feat/m10-ai-research-skill-import` 分支完成开发与全量测试后补充。
