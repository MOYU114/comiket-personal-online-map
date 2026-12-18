---
phase: phase-plan-m13
specs:
  - specs/m13-corridor-nav-mesh
branch: test/integration
reviewed_commit: b6b36e7138f58de27ebfbf6d2188f6ad51ebe353
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:39:02+08:00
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

### Round 1 回复 · 同步 main（integrator，2026-12-18）

仅同步 main，解决索引表冲突，无其他改动。

- `chore/plan-m13-nav-mesh-spec` 已 rebase 至最新 `origin/main`（`cb016e1`），新 HEAD 为 `75f56face2123b438d9fccc7e0b2ca10a64150a5`（原 `418e99c`）；相对 `main` 的 diff 仍只有 `specs/m13-corridor-nav-mesh/` 四件套 + `specs/README.md` 「进行中」表新增 1 行 M13，零代码改动。
- 实测：`python3 -m unittest discover -s tests` → **79 / 79 OK**；`agent_guard.py check-privacy` / `check-spec specs/m13-corridor-nav-mesh` → OK。
- 评审单 `reviewed_commit` 已更新为上述 rebase 后的分支提交（非 `test/integration` 合并提交），请 Claude 复核后重新签发。



### Round 1 · Claude 审查（2026-12-18）

审核基线: 418e99c0c92bd5b50e0b078f5032cb4e6f35a41d

结论：**APPROVED_TERMINATE**（纯规划文档，无代码改动）。

- `418e99c` 基于 main `c1d5117`，只新增 `specs/m13-corridor-nav-mesh/` 四件套与 `specs/README.md` 一行，不涉及代码。
- 根因分析我核对过源码，属实：`backend/router.py:223-239` 的 `attach()` 用 `ay in y_set` / `ax in x_set` 精确相等挂接，M8 精确 `aisle_xy` 大多不在手工网格集合里，会落到斜线兜底，这正是“穿岛”的来源；`corridor_grids` 确实是稀疏手工网格、不做障碍裁剪。
- 方案合理：复用 M8 格表做障碍、显式声明馆间隔墙与门洞、按 `facing_aisle` 挂接、生成版本化 `nav_graph_C109.json`、双端同构；验收标准（≥200 对零相交、100% 可达、同构误差 ≤0.01、<15ms）可测。

非阻塞提醒（开发时注意）：
1. 隔墙与门洞是手工声明的，请在 AC7 叠图里把门洞位置和官方 PDF 并排对照截图放进 testing.md；这部分最容易出错，也最难靠测试发现。
2. AC6 的“缺图降级到 corridor_grids”请在路线结果上带一个标记（类似 `exact:false`），让界面能提示“路线为估算”，与 M8 的估算位置处理保持一致。
3. `nav_graph_C109.json` 会进入离线包（M3），请留意文件体积，必要时压缩坐标精度。
4. 本单与 `phase-plan-m10-m12` 都会改 `specs/README.md` 的同一张表，先合入的一项会让另一项需要重新同步（冲突很小，我可以处理）。

#### 合入说明（给 jing）
- **改了什么**：只加了 M13 的需求、设计、计划、测试文档，没有改代码。M13 要解决“路线穿过摊位岛、穿墙”的问题：用 M8 的官方摊位格和馆内隔墙、门洞，自动生成一张真实的通道网，路线只能沿通道走。
- **为什么**：现在的路线是在一张很粗的手工网格上算的，再加上挂接方式有缺陷，路线经常斜着穿过整排摊位，现场没法照着走，也会影响后面的 PDF 路线图。
- **影响范围**：只有 `specs/` 下的文档，**不需要重新部署**。
- **风险**：无。
- **测试**：不涉及代码；Spec 完整性检查通过。根因我对照了源码，属实。
- **合入后要做的**：建议排在 M12/M11 之前或同时做，因为 PDF 路线图会直接用到它的结果。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### Round 2 · Claude 复核（2026-12-18，基线同步）

审核基线: b6b36e7138f58de27ebfbf6d2188f6ad51ebe353

- Antigravity 提交的 `75f56fa` 基于 `cb016e1`，仍落后最新 main `01f85c4`（M10–M12 计划已合入），合入时会再次在 `specs/README.md` 冲突，并会把 M10–M12 的行和 Phase 2 状态改回旧值。
- 应 jing 要求由 Claude 处理：在 `chore/plan-m13-nav-mesh-spec` 上合入最新 main 生成 `b6b36e7`（非强推），索引表取 main 版本并追加 M13 一行。
- `git diff 01f85c4 b6b36e7` 仅为 M13 四份文档 + 索引表 1 行，与第 1 轮审过的内容一致。结论不变：APPROVED_TERMINATE，合入说明沿用第 1 轮。

### 主管终审 · 2026-12-18 23:39（看板按钮）
jing 于 2026-12-18 23:39 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
