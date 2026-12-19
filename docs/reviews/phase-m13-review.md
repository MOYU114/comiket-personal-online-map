---
phase: phase-m13
specs:
  - specs/m13-corridor-nav-mesh
branch: test/integration
reviewed_commit: b668dba5a5b409ee7deb5b9b50019446484abae7
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T08:50:28+08:00
---

# Phase M13 评审单（官方通道导航图与零穿墙路径规划，Python ↔ JS 双端同构）

## 提审范围（独立功能分支 `feat/m13-corridor-nav-mesh` `1b08628`，已同步最新 `origin/main` `5b55935`）
1. **`data/nav_obstacles_C109.json` / `data/nav_graph_C109.json`（41.9 KB）**：官方可通行边界、馆间隔墙与门洞（東 1/2/3 与西 1/2 中庭连廊）、禁行服务区、東 7 斜墙通道（`A-01..A-18`）与 `w12` 下半馆全覆盖（`e123`: 338n/525e，`e7`: 167n/216e，`w12`: 184n/258e；每张图单连通分量、0 碰撞边）。
2. **`scripts/build_nav_graph.py` / `scripts/verify_nav_graph.py`**：离线构图脚本（含 `--verify` 校验单连通与全部 4,701 摊位+入口零碰撞）与 SVG 叠图核验脚本。
3. **`backend/router.py` / `backend/server.py`**：`load_nav_graph(event_code)`（校验 `^[A-Z0-9_-]{1,32}$` 与 `DATA_DIR` 解析目录防路径穿越，未建模届次优雅降级 `corridor_grids`）、朝向感知无碰撞动态挂接 `_attach_point_to_nav_graph()`、零穿墙 Dijkstra、墙体感知 `travel_cost()` 缓存，以及公开 `GET /api/nav-graph`。
4. **`static/core/router.js` / `static/core/data_provider.js` / `static/app.js` / `scripts/sync_mobile_assets.py` / `tests/fixtures/golden_vectors.json`**：JS 同构通道网寻路（含相同 `event_code` 正则防护）、离线 SQLite 与 Capacitor 资产打包（`nav_graph_C109.json`）、客户端实时重算 `/api/nav-graph` 预加载、更新黄金向量。
5. **`tests/test_nav_mesh_routing.py` / `tests/test_js_router_parity.js` / `tests/test_m5_realtime_reroute.py`**：9 项 M13 回归（TC-M13-01..09，含 4,701 摊位零碰撞挂接、225 对对抗路径 0 穿墙/穿岛、Python↔JS 精确一致、路径穿越 404 防护、单次查询 <15ms），同步更新 `specs/m13-corridor-nav-mesh/{roadmap,testing}.md`、`docs/api.md`、`docs/design/architecture.md`。

## 基线与同步说明
- 独立 Verifier 已在干净 detached worktree 验证 `b1baea5`（含 Verifier 提出的 `/api/nav-graph?event=...` 路径穿越修复）：121/121 OK、`build_nav_graph.py --event C109 --verify` OK、`M13_JS_PARITY_OK`、`check-privacy` / `check-spec` OK。
- integrator 已将最新 `origin/main`（`5b55935`）无冲突常规合入 `feat/m13-corridor-nav-mesh` 得到 `1b08628`（非强推），分支重跑 126/126 OK；合入 `test/integration` 时 `backend/router.py`、`backend/server.py`、`docs/api.md`、`static/core/router.js` 4 处纯增量冲突均保留 M14/M18/M16/M13 全部改动。

## 测试同步摘要（详见 `specs/m13-corridor-nav-mesh/testing.md`）
- 功能分支 `feat/m13-corridor-nav-mesh`（`1b08628`）：`python3 -m unittest discover -s tests` → **126 / 126 OK**；`node tests/test_js_router_parity.js` → `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2019`；`node --check` / `check-branch` / `check-privacy` / `check-spec specs/m13-corridor-nav-mesh` → OK。
- 集成分支 `test/integration`（合入后）：`python3 -m unittest discover -s tests` → **145 / 145 OK**；`node tests/test_js_router_parity.js` → OK；`node --check` / `check-privacy` / `check-spec specs/m13-corridor-nav-mesh` → OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-19）

审核基线: 1b086282813ca48563e52bed734724539bbe2dcb

结论：**APPROVED_TERMINATE**。

- 对症：jing 反馈“路线直接飞过摊位”。本单把各馆可走的通道、馆间隔墙和门洞建成通道网（`data/nav_graph_C109.json`，42 KB），寻路改在通道网上走，摊位从朝向的通道一侧接入。
- 独立验证（我自己的脚本，与提审测试无关）：東1–3、東7、西1–2 各 6 组、每组 10 个随机摊位排路线，逐段检查路线线段是否穿过任何摊位格：**本单 778 段中 0 段穿格；当前 main 895 段中 386 段穿格**。
- 构图校验：`build_nav_graph.py --verify` 通过（各馆单连通、4,701 个摊位和全部入口都能接入）；Python 与 JS 寻路结果一致（`M13_JS_PARITY_OK`）。JS 未使用正则后行断言。
- 性能：60 个摊位排一次路线 3.2 秒，比当前 main 的 6.3 秒还快；20 个摊位 0.2 秒。
- 安全：`/api/nav-graph?event=` 的届次参数有正则白名单并校验解析后的目录，无法读取其他文件；没有通道网的届次自动退回旧算法。
- 文档门禁：新脚本、新接口已写进架构与接口文档，本地回放通过；`check-privacy` OK。
- 测试：126 个 OK（装 / 不装 PyMuPDF）。

合入顺序提醒：本单基于当前 main，现在可以直接合。M18 与本单都改了 `backend/server.py`、`docs/api.md`，谁后合入谁需要再同步一次 main；M16 与本单在 `backend/router.py`、`static/core/router.js` 大面积冲突，M16 必须在本单合入后再重整。

#### 合入说明（给 jing）
- **改了什么**：路线不再从摊位上“飞过去”，而是沿着通道走，从摊位朝向的那一侧进出；跨馆时走门洞。地图、手机端和导出的 PDF 都用这套新路线。
- **为什么**：你看到的路线穿过摊位，是因为旧算法只在粗网格上找路，不知道哪里是摊位、哪里是墙。
- **影响范围**：后端和前端的寻路、离线安卓版、新增一份通道数据和一个接口。**合入后需要重新部署**（看板自动触发）。
- **风险**：中低。改动大，但我随机生成了 36 组路线逐段核对，没有一段穿过摊位，速度也比原来快。
- **测试**：126 个测试全过。
- **合入后要做的**：部署后排一次路线，放大地图看路线是否都在通道上；再导出一次 PDF 对照。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 复核 · Claude（2026-12-19，同步 main 82a78a3 后）

审核基线: b668dba5a5b409ee7deb5b9b50019446484abae7

结论：**APPROVED_TERMINATE**。

- 本次只是把最新 main（含归档 + 补文档）合进来并解决文档冲突。我逐行比对：相对上次通过的版本，代码改动**完全一致**（0 行差异），只有 `docs/` 和 `specs/` 的合并结果不同。
- 与最新 main 合并后全量测试 126 个 OK；`check-privacy` OK。
- 本单现在可以直接合入 main（与最新 main 合并无冲突）。

#### 合入说明（给 jing）
- 内容与上一轮相同：**路线贴通道**。本次只是同步了最新 main，没有新功能改动。
- **影响范围**：需要重新部署（看板自动触发）。
- **测试**：126 个测试全过。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）

### Round 2 回复 · 同步 main（integrator，2026-12-19）

仅同步 main（82a78a3），解决 docs/api.md 冲突，无其他改动。

- `feat/m13-corridor-nav-mesh` 常规合入最新 `origin/main`（`82a78a3`）得到 `b668dba5a5b409ee7deb5b9b50019446484abae7`（原 `1b08628`），`git merge-tree --write-tree origin/main HEAD` 零冲突。
- 分支实测：**126 / 126 OK**，`node tests/test_js_router_parity.js` (`M13_JS_PARITY_OK:pairs=11:steps=9:meters=2019`)，`node --check` / `check-privacy` / `check-spec specs/m13-corridor-nav-mesh` OK；旧终止标记已移除，请 Claude 复核后重新签发。

### 主管终审 · 2026-12-19 08:50（看板按钮）
jing 于 2026-12-19 08:50 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
