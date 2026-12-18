# Task Roadmap（M10 · `m10-ai-research-skill-import`）

> **角色分工**：本 Spec 由 Planner 定稿；代码实现、单测编写与提审由实现 Agent 在独立分支 `feat/m10-ai-research-skill-import`（从最新 `main` 切出）完成。

- [x] **T0（Planner）**：完成需求对齐与 `specs/m10-ai-research-skill-import/` 四件套定稿
- [x] **T1（Coder）**：编写仓库内唯一标准 Skill `docs/skills/comiket-x-research/SKILL.md`，确保输出列头与格式严格对齐 `backend/db.py` `CSV_FIELDS` 且零真实隐私信息
- [x] **T2（Coder）**：在 `backend/server.py` 新增 `GET /api/skills/comiket-x-research`（支持 JSON 读取与 `?download=1` 附件下载），并在 `Dockerfile` 同步打包 `docs/skills`
- [x] **T3（Coder）**：将 PC 顶部栏与手机抽屉的「从 X 链接添加」按钮统一改名为 `➕ 添加摊位`；升级导入弹窗集成「下载/复制 AI Skill + 选择 CSV / 选择 AI 输出文件夹」统一复用 `/api/booths/import-csv`（合并模式复用 `merge_user_booths` 保留已有 `bought` 状态）
- [x] **T4（Coder）**：编写单测 `tests/test_m10_skill_import.py`（Skill 文件格式与隐私校验、API 200/下载头/404、按钮更名与 CSP 校验、Skill 样例 CSV 端到端导入与多文件合并验证），跑通全量 86 项测试
- [ ] **T5（Coordinator / Integration）**：通过独立验证后合入 `test/integration` 并在同一次推送中提交 `docs/reviews/phase-m10-review.md`（`reviewed_commit` 填 `feat/m10-ai-research-skill-import` 分支最新提交）
