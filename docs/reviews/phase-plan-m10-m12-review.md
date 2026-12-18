---
phase: phase-plan-m10-m12
specs:
  - specs/fix-search-autofill
  - specs/m10-ai-research-skill-import
  - specs/m12-catalog-cell-highlight
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: 3d2702c83ef3fb59d2af781d89aa0ccfea05e0a5
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:08:00+08:00
---

# Phase Plan-M10-M12 独立评审单（纯 Spec 规划立项：搜索自动填充热修 + M10 / M12 / M11 四件套）

## 1. 提审范围（`chore/plan-m10-m11-m12-specs` `3d2702c` → `test/integration` `616417b`）
本次为 **Planner 角色纯文档立项提交（零业务代码改动）**：严格遵循主管（jing）要求，仅落盘 4 个已拍板需求的 Spec Coding 四件套与总索引更新，后续代码实现将由独立 Coder Agent 按各子模块分支逐一落地并另开评审单。

本分支从最新 `origin/main`（`476672f`）直接切出，**与 `phase-2` 及其他在审分支完全解耦**，可独立合入 `main`：

1. **`specs/fix-search-autofill/`**（规划实现分支 `fix/search-autofill`，独立热修）：
   - 修复 Chrome 密码管理器误将邮箱自动填充进右侧搜索框 `#searchInput`，导致卡片/表格视图变空且“全部”筛选无果的问题；增加空筛选状态一键重置按钮。
2. **`specs/m10-ai-research-skill-import/`**（规划实现分支 `feat/m10-ai-research-skill-import`，独立功能）：
   - 顶栏「➕ 从 X 链接添加」按钮统一更名为「➕ 添加摊位」；
   - 新增一套统一标准 AI 调研 Skill（`docs/skills/comiket-x-research/SKILL.md`）及站内入口（一键下载/复制提示词），引导用户由本地 AI 按统一 CSV Schema 调研并复用既有 `POST /api/booths/import-csv` 批量导入（支持选单文件或直接选输出文件夹读取 CSV）。
3. **`specs/m12-catalog-cell-highlight/`**（规划实现分支 `feat/m12-catalog-cell-highlight`，实现依赖 M8/M9 合入 `main`）：
   - 参照 Comiket Web Catalog 视觉方案，基于 M8 已建模的 4,701 格官方摊位矢量几何数据（含 `a`/`b`/`ab` 拆格与东 7 倾斜四边形），以精确半格/整格颜色高亮替代现有大圆点与引线气泡，并按过道侧放置紧凑 `#序号` 角标（支持同格双画师分色）。
4. **`specs/m11-export-map-pdf/`**（规划实现分支 `feat/m11-export-map-pdf`，实现依赖 M12）：
   - 将「📋 导出 Obsidian MD」替换为「📄 导出路线图 PDF」；
   - 参照 Comiket Web Catalog 打印版布局，通过 PyMuPDF（`fitz`）生成高清矢量标注地图页（纯半格/整格配色 + 动线箭头 + `#序号`，地图上不堆叠大块文字气泡）+ 下方/附页按 `#1, #2, #3...` 顺序排列的采购核对清单表。
5. **`specs/README.md`**：
   - 登记上述 4 个 Spec 模块目录、目标实现分支、当前状态（`📋 Spec 定稿，待实现`）与预期评审文档路径。

## 2. 独立分支基线与实测验证结果
- 独立分支基线校验：`git log --oneline origin/main..3d2702c83ef3fb59d2af781d89aa0ccfea05e0a5` 仅包含 1 个提交 `3d2702c`（父提交直接为 `origin/main` `476672f`）；
- 改动文件范围：`git diff --stat origin/main..3d2702c` 仅变更 `specs/` 下 17 个 Markdown 文件（449 insertions, 0 deletions），**零代码文件改动**；
- `python3 scripts/agent_guard.py check-branch` → **OK**；
- `python3 scripts/agent_guard.py check-privacy` → **OK**（另经正则扫描确认 4 个 Spec 目录无真实邮箱、X 账号或私有 Sheet ID）；
- `python3 scripts/agent_guard.py check-spec`（分别校验 `specs/fix-search-autofill`、`specs/m10-ai-research-skill-import`、`specs/m12-catalog-cell-highlight`、`specs/m11-export-map-pdf`）→ **4/4 OK**；
- `python3 -m unittest discover -s tests`（于 `chore/plan-m10-m11-m12-specs` `3d2702c`）→ **Ran 57 tests in 11.599s — OK**。

## 3. Claude 评审意见区

<!-- 请 Claude Reviewer 核对 4 套 Spec 的范围、接口设计、依赖顺序、隐私红线与测试计划；通过后请将 status 改为 APPROVED_TERMINATE 并在正文独占一行写入终止标记，如需修订请改为 CHANGES_REQUESTED 并编号列明意见。 -->

---

## 4. Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
