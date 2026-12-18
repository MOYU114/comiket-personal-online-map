---
phase: phase-m10
specs:
  - specs/m10-ai-research-skill-import
branch: test/integration
reviewed_commit: 619644a48dc330260877d473bc7d2dffb3f7bfac
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:40:00+08:00
---

# Phase M10 评审单（AI 调研 Skill 标准化 + 统一 CSV/文件夹导入 + 「➕ 添加摊位」更名）

## 提审范围（独立功能分支 `feat/m10-ai-research-skill-import` `619644a`，基于最新 `origin/main` `cb016e1`，单提交）
1. **`docs/skills/comiket-x-research/SKILL.md`**：仓库内唯一标准 AI 调研 Skill，CSV 核心 17 列 / 完整 33 列与 `backend/db.py` `CSV_FIELDS` 完全对齐，样例仅含占位数据，零真实个人信息。
2. **`backend/server.py` / `backend/config.py` / `Dockerfile`**：新增公开只读 `GET /api/skills/comiket-x-research`（默认 JSON，`?download=1` 附件下载，`?format=text` 纯文本，文件缺失 404）；`Dockerfile` 增加 `COPY docs/skills ./docs/skills`。
3. **`backend/db.py`**：`import_csv_text_for_user(..., replace=False)` 走 `merge_user_booths`（保留已有 `bought`，按 `id` / `(handle, day)` / `(artist, booth, day)` 匹配），合并行 `booth` 变化时重新解析官方坐标。
4. **`static/index.html` / `static/styles.css` / `static/app.js`**：PC 顶栏与移动端抽屉按钮更名为 `➕ 添加摊位`（DOM id 不变）；导入弹窗新增 AI Skill 下载/复制与 CSV 单/多文件、AI 输出文件夹（`webkitdirectory`，含特性检测降级）统一导入，顺序复用 `POST /api/booths/import-csv`（首个文件 replace，其后 `replace: false`）；零内联 `onclick=`。
5. **`tests/test_m10_skill_import.py`**（7 项）与 `specs/m10-ai-research-skill-import/{roadmap,testing}.md` 更新。

## 基线与同步说明
- 作者分支原基于 `c1d5117`，已由 integrator rebase 至最新 `main` `cb016e1`：因 `main` 已合入 M10 Spec 四件套，`roadmap.md` / `testing.md` 出现 add/add 冲突，采用功能分支版本（仅勾选任务与追加实测记录，其余与 `main` 一致）；代码无其他改动。
- 作者提审前由独立 Verifier 对 rebase 前 `0fc6a3d` 验证通过（86/86）。

## 测试同步摘要（详见 `specs/m10-ai-research-skill-import/testing.md`）
- 功能分支 `feat/m10-ai-research-skill-import`（`619644a`）：`python3 -m unittest discover -s tests` → **86 / 86 OK**
- `node --check static/app.js static/mobile.js`：OK
- `python3 scripts/agent_guard.py check-privacy` / `check-spec specs/m10-ai-research-skill-import`：OK
- 集成分支 `test/integration`（合入后）：合入 M13 plan、M6 drive header 与本功能后 `python3 -m unittest discover -s tests` → **88 / 88 OK**。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
