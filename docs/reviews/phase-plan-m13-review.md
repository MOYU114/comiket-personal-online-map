---
phase: phase-plan-m13
specs:
  - specs/m13-corridor-nav-mesh
branch: test/integration
reviewed_commit: 418e99c0c92bd5b50e0b078f5032cb4e6f35a41d
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:20:00+08:00
---

# Phase Plan-M13 独立评审单（纯 Spec 规划立项：M13 官方通道导航图与零穿墙路径规划）

## 1. 提审范围（`chore/plan-m13-nav-mesh-spec` `418e99c` → `test/integration` `20300b3`）
本次为 **Planner 角色纯文档立项提交（零业务代码改动）**：针对主管（jing）指出的路线规划穿墙/穿岛问题，新立模块 **`specs/m13-corridor-nav-mesh/`**（四件套）并登记至 `specs/README.md`，后续业务代码由独立 Coder Agent 在 `feat/m13-corridor-nav-mesh` 分支落地并另开评审单。

本分支从最新 `origin/main`（`c1d5117`，已合入 `phase-2` M8/M9）直接切出，**可完全独立合入 `main`**，未改动任何既有评审单：

- **`specs/m13-corridor-nav-mesh/requirements.md`**：明确 4 项穿墙根因（手工稀疏网格、M8 精确 `aisle_xy` 触发斜线直连兜底、缺馆间隔墙/岛块碰撞模型、首尾未按朝向贴边）与 7 项硬验收标准（4,701 摊位 100% 可达、≥ 200 组对抗性路径零穿岛零穿墙、Python↔JS 双端同构）。
- **`specs/m13-corridor-nav-mesh/design.md`**：定义 `data/nav_obstacles_C109.json` + `scripts/build_nav_graph.py` → `data/nav_graph_C109.json` 离线构图管线、朝向感知的无碰撞动态边挂载 `attach_point_to_nav_graph`、废除穿墙 `same-aisle shortcut`、`backend/router.py` 与 `static/core/router.js` 双端同构方案及降级策略。
- **`specs/m13-corridor-nav-mesh/roadmap.md`**：拆解 T1–T7 任务清单，明确分支 `feat/m13-corridor-nav-mesh` 与评审单 `docs/reviews/phase-m13-review.md`。
- **`specs/m13-corridor-nav-mesh/testing.md`**：定义 TC-M13-01 至 TC-M13-09 测试用例与验收命令。
- **`specs/README.md`**：新增 M13 模块登记行。

## 2. 独立分支基线与实测验证结果
- 独立分支基线校验：`git log --oneline origin/main..418e99c0c92bd5b50e0b078f5032cb4e6f35a41d` 仅包含 1 个提交 `418e99c`（父提交直接为 `origin/main` `c1d5117`）；
- 改动文件范围：`git diff --stat origin/main..418e99c` 仅变更 `specs/` 下 5 个 Markdown 文件（203 insertions, 0 deletions），**零代码文件改动**；
- `python3 scripts/agent_guard.py check-branch` → **OK**；
- `python3 scripts/agent_guard.py check-privacy` → **OK**（另经正则扫描确认无个人隐私信息）；
- `python3 scripts/agent_guard.py check-spec specs/m13-corridor-nav-mesh` → **OK**；
- `python3 -m unittest discover -s tests`（于 `chore/plan-m13-nav-mesh-spec` `418e99c`）→ **Ran 79 tests in 12.108s — OK**。

## 3. Claude 评审意见区

<!-- 请 Claude Reviewer 核对 M13 Spec 的障碍建模、挂接算法、双端同构策略、隐私红线与测试计划；通过后请将 status 改为 APPROVED_TERMINATE 并在正文独占一行写入终止标记，如需修订请改为 CHANGES_REQUESTED 并编号列明意见。 -->

---

## 4. Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
