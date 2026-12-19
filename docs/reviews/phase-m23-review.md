---
phase: phase-m23
specs:
  - specs/m23-ab-half-cells
branch: fix/m23-offline-coords
integration_branch: test/integration
scope: venue
scope_exempt: scripts/build_booth_cells.py, scripts/verify_booth_cells.py, scripts/export_golden_vectors.py, static/core/data_provider.js  # 三个脚本是格表生成/校验/金标向量导出，只服务 venue 格表，scopes.json 未登记；data_provider.js（offline）只在 _rowToBooth 精确命中格表时按新格表取 x/y/ax/ay，与 backend/db.py 读路径一致，不改同步/缓存/用户隔离
reviewed_commit: 76ee537fcaceab1699b014f175f037bc7babf8a0
round: 1
status: APPROVED_TERMINATE
spec_partial: false
tests_synced: true
docs_exempt: ""
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T20:40:48+08:00
---

# M23 评审单 · 修正摊位格 a/b 半格划分方向（scope: venue）

## 1. 提审范围与依赖

- **功能分支基线**：`feat/m23-ab-half-cells` 从最新 `origin/main`（`942e994`）切出；本单审核提交 **`04ade1d40370134f176a3f6bad82bb0525b2eb13`**。
- **集成测试**：已合入 `test/integration`（基于 `8dbe0a3` 的合并提交 `59e8c25`；仅 `specs/README.md` 与既有 M22 行自动合并，无冲突）。
- **scope**：`scope: venue`。无跨范围代码改动（未改 `static/core/data_provider.js`、`route_plan.js` 等 offline/editor 共享文件），`scope_exempt` 留空。
- **规格**：`specs/m23-ab-half-cells/{requirements,design,roadmap,testing}.md` + `design/` 截图证据；`docs/design/architecture.md` 已补 M23 条目；`specs/README.md` 已加索引行。
- **参考截图**：需求方提供的规则图 `@image#1`（`Clipboard_Screenshot.png`，岛 54–60 / 01–07），已随 Spec 入库为 `specs/m23-ab-half-cells/design/Clipboard_Screenshot.png`。

![M23 规则截图：岛 54–60 / 01–07 的 a/b 划分](../../specs/m23-ab-half-cells/design/Clipboard_Screenshot.png)

## 2. 变更清单

1. **共享规则**（`backend/cell_geometry.py`）：新增 `ISLAND_RING_CELL_DIRS` / `island_half_cell_dir(column, row)`——岛左列中间行 `down`（a 上 b 下）、右列中间行 `up`（a 下 b 上）、顶端行 `left`（a 右 b 左）、底端行 `right`（a 左 b 右）；`compute_half_cell_polygon` / `compute_cell_divider` 语义不变（给定 `dir` 时本就满足「上游 a、下游 b」）。非法入参抛 `ValueError`。
2. **生成逻辑**（`scripts/build_booth_cells.py`）：`_extract_island_column_cells` 按每个岛（sub-block）的行索引区分 top/middle/bottom，调用 `island_half_cell_dir` 生成 `dir`；右列仍自下而上、左列自上而下编号，`tier`/`facing_aisle`/`corner_nums` 不变。
3. **三图全量重算**（`data/booth_cells_C109.json`）：由本地 C109 官方 B4 PDF 重新抽取 e123 / e7 / w12，`total=4701`、`by_map={e123:2187,e7:1014,w12:1500}` 不变；**1116 格变化**（279 个岛 × 4 个拐角行格），仅 `dir`/`a`/`b` 变化，`tier`/`cell_bbox`/`ab`/`aisle_xy` 零变化。按图 e123 576 / w12 376 / e7 164。
4. **校验与夹具同步**：`scripts/verify_booth_cells.py` 10 条角格 SPOT_CHECKS 期望 `dir` 更新；`scripts/export_golden_vectors.py` 路线场景改用与 `test_m3_android_offline.py` 一致的 legacy parity 配置（去掉 `hall_entrances`）并重导 `tests/fixtures/golden_vectors.json`（6 条坐标向量 + 6 个路线场景的摊位坐标/终点随新半格位置更新）。
5. **既有测试同步**：`tests/test_booth_cells.py`（`down` 取样 `東1 カ-45`→`カ-44`）、`tests/test_m12_cell_highlight.py`（取样与 Alpha `cell_dir`→`right`）、`tests/test_ci_workflow.py`（東7 I-13a 徽章锚点 `[27.9066, 31.4015]`）、`tests/test_hall_routing.py`（走廊末端 y `84.06`、`approach_meters` 87）。
6. **新增回归**（`tests/test_m23_ab_half_cells.py`，9 项）：截图岛 14 格逐格断言；279 岛结构断言（1116 个竖切拐角行格）；4701 格「a 上游、b 下游」全表不变量；壁摊/门摊各至少一例；四个消费方（地图涂色、M21 选展位面板、路线终点、PDF 导出）均取新半格位置。

## 3. 四个消费方为何自动生效（无代码改动）

| 消费方 | 取数路径 | 说明 |
| :--- | :--- | :--- |
| 地图半格涂色 / 分隔线 | `static/app.js` → `b.cell_dir` → `cg.computeHalfCellPolygon` / `computeCellDivider` | 直接消费格表 `dir` |
| M21 选展位面板 | `booth_selector.js`（catalog）+ `app.js::updateLocationPreview` → `ComiketCoords.resolveBoothCoords` | 直接消费格表 `a`/`b`/`dir` |
| 路线终点 | `backend/coords.py` / `static/core/coords.js` → `x/y/ay` → `router.py` 走廊末端 | `ay` 对齐新半格 y |
| PDF 导出 | `backend/pdf_exporter.py::_resolve_booth_cell_meta` → `_lookup_raw_cell` 读 `dir` | 半格多边形/分隔线随 `dir` |

## 4. 验证与截图对比

- **生成一致性**：改动前先用同一份本地 B4 PDF 跑原脚本，逐格复现仓库现有 `booth_cells_C109.json`（`cells` 完全相等），确认重算来源无漂移后再应用修正。
- **全量单测（特性分支）**：装 PyMuPDF `Ran 294 tests ... OK (skipped=1)`；不装 PyMuPDF（`sitecustomize` 拦截 `fitz`/`pymupdf`）`Ran 294 tests ... OK (skipped=9)`。
- **全量单测（合入 `test/integration` 后）**：装 PyMuPDF `Ran 325 tests in 118.093s OK (skipped=1)`；不装 PyMuPDF `Ran 325 tests in 97.122s OK (skipped=9)`。
- **浏览器截图对比**（Playwright + 本机 Chrome 无头，本地 `app.py` 分别以改动前/后格表启动，隔离 `DB_PATH`，注册虚构账号并写入截图岛 10 个 a/b 摊位，`focusPoint(90.8, 60.6, 12)` 后裁切到岛区域）：
  - 修正前 `m23-before.png`：顶端行 54/07 与底端行 60/01 均为横切。
  - 修正后 `m23-after.png`：顶端行 54/07 竖切（a 右 b 左）、底端行 60/01 竖切（a 左 b 右），中间行仍横切，与 `@image#1` 一致。
  - 并排对比 `m23-before-vs-after.png`：像素差 12050 / 308502（3.91%），差异集中在角格着色与分隔线。

![修正前（左）与修正后（右）](../../specs/m23-ab-half-cells/design/m23-before-vs-after.png)

- **不迁移说明**：无 DB schema 变更，已有用户摊位记录只是按新格表解析出新的显示位置；`verify_booth_cells.py` 全表 4701 格半格包含性与 spot checks 通过。

## 5. 请重点核对

1. 截图岛 54–60 / 01–07 的 14 格 a/b 方向是否与 `@image#1` 逐格一致（`tests/test_m23_ab_half_cells.py::test_screenshot_island_54_60_and_01_07_every_cell`）。
2. 279 个岛的顶/底端行竖切、中间行横切是否全部正确，`tier`/`cell_bbox`/`ab`/`aisle_xy` 是否确实未变（见 `testing.md` §4.1）。
3. 壁摊（`wall`）与门摊（`shutter`）是否满足沿墙面逆时针先 a 后 b（`test_wall_and_door_booths_ccw_first_a_then_b`）。
4. 四个消费方是否都取新半格位置（`TestM23Consumers` 4 项 + 既有 M11/M12/M21/路由测试同步）。
5. `reviewed_commit` 是否指向特性分支提交 `04ade1d`，`tests_synced: true`，且本单与合入改动同次推送至 `origin/test/integration`。

## 6. 首轮协审（Codex，04ade1d；待 Claude 签发）

建议 CHANGES_REQUESTED。以下为独立技术意见，不代签 Claude 状态。

### R1 · 离线存量摊位读取时，新方向和旧坐标混用（AC5）

`static/core/data_provider.js:685–720` 的 `_rowToBooth` 解析了新格表的方向与边框，却从旧行直接取 `x/y/ax/ay`（713–716）。778、1067 行将这样的记录交给离线路由；`static/core/router.js:148–151` 对左右通道使用传入的 `pt.y`。例如東1 ウ-01a 从横切改为竖切，旧 y=64.08，新 y=63.8。涂色已变，旧行的靠摊点仍可能落在原位置。`tests/test_m23_ab_half_cells.py:351–372` 用新解析值构造路线输入，未覆盖旧行。对照 `backend/db.py:487–492` 的动态解析。

复现（在 04ade1d 下，先查看两版原始 a 点及读取路径）：

```sh
for ref in 942e994 04ade1d; do
  git show "$ref:data/booth_cells_C109.json" | python3 -c 'import json,sys; c=json.load(sys.stdin)["cells"]["e123:ウ:1"]; print(c["dir"],c["a"])'
done
git show 04ade1d:static/core/data_provider.js | nl -ba | sed -n '685,721p;778p;1067p'
```

在离线测试库用旧版添加東1 ウ-01a，保留数据库、换新格表重启，不编辑记录，比较 `listBooths()` 与 `resolveBoothCoords` 的四坐标，再与同版新建记录比较路线靠摊点。此处为代码路径核对，未做真机升级。请补旧行回归；精确命中时按新格表动态取值，保留手动、未解析和非适用展位的回退，不要求写库迁移。若涉及共享文件按 scope 规则说明。

### 实测依据

- `942e994..04ade1d` 共 21 文件；参考图 14 格、279 岛顶底竖切与中间横切、左右列编号符合规则。4701 格仅 1116 格的 `dir/a/b` 变化（e123 576、e7 164、w12 376），壁摊、门摊及其他字段无漂移。生成脚本调用共享方向表。未独立重抽官方 PDF。
- `python3 -B -m unittest discover -s tests -p test_m23_ab_half_cells.py -v` 9/9，含地图、选位、路线、PDF；`python3 -B -Wignore -m unittest discover -s tests -q` 退出 0。`python3 -B scripts/verify_booth_cells.py` 零错误。`scripts/agent_guard.py` 的 check-branch、check-spec specs/m23-ab-half-cells、check-privacy 均通过。
- `build_golden_vectors()` 重建结果与夹具相等，legacy 配置与 `tests/test_m3_android_offline.py:42` 一致，未见无关路由配置漂移。

---

## Claude 审核 R1（2026-12-19）

审核基线: 76ee537fcaceab1699b014f175f037bc7babf8a0（`fix/m23-offline-coords`，含 `feat/m23-ab-half-cells` 04ade1d 全部提交）

**结论：APPROVED_TERMINATE**

按 jing 要求本轮只核对代码逻辑（测试与实机检查已由 Astra 完成）。

### 核对结果
- **规则**：`ISLAND_RING_CELL_DIRS` 与 jing 的截图一致：左列中间行 `down`（a 上 b 下）、右列中间行 `up`（a 下 b 上）、顶行 `left`（a 右 b 左）、底行 `right`（a 左 b 右）。`build_booth_cells.py` 按每个岛自己的行序号判断顶/中/底。
- **数据**：独立脚本核对新格表 4701 格：竖切 1116 格（岛 378+378、角 180+180，正好 279 岛 × 4），没有单行岛；全部 a/b 点与 `dir` 一致（東7 A 斜墙 18 格 `diag_up_right` 正确，与 main 相同）；壁摊 199、门摊 72 的 `dir` 全部与编号递增方向一致，本单未改动。
- **消费方**：地图涂色、M21 选摊、PDF 导出都从格表现取 `dir`；`backend/db.py` 读库时已按格表重算坐标。**离线（Codex 协审 R1）已修**：76ee537 让 `_rowToBooth` 在精确命中且 `map_id` 一致时用新格表的 `x/y/ax/ay`，手动、未解析、`pending`、跨图、西3 行保留原值；新增旧行回归用例。
- **CI**：04ade1d 与 76ee537 的 GitHub CI（verify 双环境）均为绿。
- **范围门禁**：三个格表脚本与 `data_provider.js` 已写入 `scope_exempt`。
- **共享 worktree**：`test-integration` worktree 已还原到 89e6dce、工作区干净；28ad275 / 10e1f9f 不在任何远端分支；`origin/test/integration` 上 M23 只多出 59e8c25 与 ebca10f，无夹带。

### 建议（不阻塞）
- 离线判断比服务器多一个 `map_id` 一致条件，略严，不影响正确性。
- `scopes.json` 可把格表脚本登记到 venue。
- 合入顺序在 M22 之后；76ee537 与 main 2c0cebc 三方合并无冲突，M22 合入后如看板提示“需同步 main”，由开发方 rebase 并更新 `reviewed_commit`。

#### 合入说明（给 jing）
- **改了什么**：摊位格 a/b 半格按“每个岛逆时针”重算：岛的顶行和底行改成左右切（顶行 a 右 b 左，底行 a 左 b 右），中间行不变。共 1116 个格子变化，地图涂色、选摊面板、路线终点和 PDF 导出都用新位置；手机离线版旧存摊位打开时也自动用新位置。
- **为什么**：原来顶行和底行切错方向，a/b 涂色和路线终点落在错的半格。
- **影响范围**：格表数据、格表生成脚本、离线读取坐标一处；不动数据库，无需迁移。
- **风险**：低。壁摊、门摊和其他字段未变。
- **合入后要做**：无。

### 主管终审 · 2026-12-19 20:40（看板按钮）
jing 于 2026-12-19 20:40 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
