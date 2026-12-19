# M23 · 测试文档（与 Claude 同步的实测记录）

## 1. 测试计划

| 层 | 内容 | 命令 / 用例 |
| :-- | :--- | :--- |
| 生成一致性 | 原脚本可从本地 B4 PDF 逐格复现现有格表 | `python3 scripts/build_booth_cells.py --event C109 --local-pdf-dir <pdf> --out /tmp/baseline.json` 后与仓库表比较 |
| 全表校验 | 4701 格半格包含性、spot checks、fallback | `python3 scripts/verify_booth_cells.py` / `verify_booth_cells("C109")` |
| 新增回归 | 截图岛逐格、279 岛结构、全表不变量、壁摊/门摊、四消费方 | `tests/test_m23_ab_half_cells.py`（9 项） |
| 同构与门禁 | Python/JS 几何、golden vectors、CI、隐私 | 既有 `unittest discover -s tests` 全量 |
| 浏览器 | 半格涂色修正前后截图对比 | Playwright + 本机 Chrome，裁切到截图岛 |
| 双环境 | 装 / 不装 PyMuPDF | `unittest discover -s tests -q` × 2 |

## 2. 新增回归用例（`tests/test_m23_ab_half_cells.py`，9 项）

- `test_screenshot_island_54_60_and_01_07_every_cell`：東1 ウ 最下方岛 14 格，逐格断言 `dir` 与 a/b 位置：54/07 `left`（a 右 b 左）、55–59 `down`（a 上 b 下）、06–02 `up`（a 下 b 上）、60/01 `right`（a 左 b 右）；同时断言 resolver 坐标、半格多边形形心与 a/b 点一致。
- `test_island_ring_rule_across_e123_e7_w12`：从几何重建 279 个岛，逐行用 `cg.island_half_cell_dir` 断言 `dir`；顶/底端行竖切（1116 格）、中间行横切；三张图全覆盖。
- `test_all_cells_follow_upstream_a_downstream_b`：4701 格全表断言「a 上游、b 下游」、a/b 落在各自半格多边形内且不落入兄弟半格；tier 分布含 corner/island/wall/shutter。
- `test_shared_helper_rejects_invalid_positions`：helper 六种合法组合与非法入参。
- `test_wall_and_door_booths_ccw_first_a_then_b`：壁摊 4 例（東1 ア-09/25、東3 ア-95、西2 あ-01、東7 A-04）、门摊 3 例（東1 ア-04/30、東3 ア-78），断言沿墙面逆时针先 a 后 b。
- `test_map_half_cell_coloring_uses_new_dirs`：`static/app.js` 渲染调用 + Node 侧 `computeHalfCellPolygon`/`computeCellDivider` 与 Python 数值等价、形心等于新 a/b 点。
- `test_m21_selector_preview_uses_new_half_cell_positions`：M21 catalog/validate + 预览解析返回新半格坐标，且不等于旧横切 y。
- `test_route_endpoint_uses_new_half_cell_positions`：`resolve_booth_coords` 与 `plan_route` 走廊终点使用新 `a` 的 y（63.8），不再使用旧值 64.08。
- `test_pdf_export_uses_new_half_cell_positions`：`_resolve_booth_cell_meta` 读到新 `dir`；半格多边形形心等于新 a/b 点，分隔线竖直。

## 3. 既有测试同步（因角格方向变化的期望值）

- `scripts/verify_booth_cells.py`：10 条 SPOT_CHECKS 角格 `expected_dir`（如 東1 イ-01a `up`→`right`、東2 ノ-24b `up`→`left`、東7 I-13ab `up`→`right`、西1 に-26b `down`→`right`）。
- `tests/test_booth_cells.py`：`down` 取样 `東1 カ-45` → `東1 カ-44`。
- `tests/test_m12_cell_highlight.py`：`up`/`down` 取样改为 `東1 ウ-06` / `東1 カ-44`，新增角格 `東7 I-13` 的 `right` 取样；Alpha 的 `cell_dir` 期望 `up`→`right`。
- `tests/test_ci_workflow.py`：東7 I-13a 徽章锚点 `[28.4061,31.7163]` → `[27.9066,31.4015]`（Python/JS 仍一致）。
- `tests/test_hall_routing.py`：走廊末端 y `83.74`→`84.06`（東7 W-48a）；`approach_meters` `86`→`87`（西2 い-52b）。
- `tests/fixtures/golden_vectors.json`：24 条坐标向量中 6 条、6 个路线场景（摊位坐标与 steps 终点）按新引擎重导。

## 4. 实测记录

### 4.1 生成前后差异（本地 B4 PDF 重算）

```
$ python3 scripts/build_booth_cells.py --event C109 --local-pdf-dir /tmp/c109-pdfs
[C109] Extracted e123: 2187 booth cells
[C109] Extracted e7: 1014 booth cells
[C109] Extracted w12: 1500 booth cells
[C109] Wrote 4701 booth cells -> data/booth_cells_C109.json (1197.3 KB)
```

与改动前基线对比：变化格 1116；`dir` 变化 `up→right` 279、`up→left` 279、`down→left` 279、`down→right` 279；按图 e123 576 / w12 376 / e7 164；`tier`/`cell_bbox`/`ab`/`aisle_xy` 变化均为 0；`stats` 不变。

`python3 scripts/agent_guard.py check-branch`、`check-privacy`、`check-spec specs/m23-ab-half-cells` 均 OK。

### 4.2 全量单测（装 PyMuPDF）

```
$ python3 -B -m unittest discover -s tests -q
Ran 294 tests in 131.627s
OK (skipped=1)
```

### 4.3 全量单测（不装 PyMuPDF）

用 `sitecustomize.py` 在 `PYTHONPATH` 拦截 `fitz`/`pymupdf` 导入模拟未安装环境：

```
$ PYTHONPATH=/tmp/no_fitz python3 -B -m unittest discover -s tests -q
Ran 294 tests in 193.241s
OK (skipped=9)
```

> 说明：`test_nav_mesh_routing.test_tc_m13_08_performance_benchmark` 为机器负载敏感的计时断言，曾在一次全量运行中报 519.71ms / 801.88ms（阈值 500ms / 15ms）；单独复跑通过（8.96s 用例组）且上述两次完整全量运行均通过，未放宽阈值。跳过的 9 项均为 PyMuPDF 依赖用例。

### 4.3b 合入 `test/integration` 后的集成回归

特性分支合入 `test/integration`（基线 `b392146`，仅 `specs/README.md` 与 M22 行自动合并、无冲突）后，在合并树运行全量：

```
$ python3 -B -m unittest discover -s tests -q
Ran 325 tests in 118.093s
OK (skipped=1)

$ PYTHONPATH=/tmp/no_fitz python3 -B -m unittest discover -s tests -q
Ran 325 tests in 97.122s
OK (skipped=9)
```

### 4.4 浏览器截图对比

Playwright + `/Applications/Google Chrome.app` 无头模式，本地 `app.py` 分别以**改动前**与**改动后**格表启动（隔离 `DB_PATH`），注册虚构账号并写入截图岛 10 个 a/b 摊位，`window.MapViewport.focusPoint(90.8, 60.6, 12)` 放大后裁切到岛区域：

- `design/m23-before.png`：顶端行 54/07 为横切（上下两半着色），底端行 60/01 亦横切 —— 旧错误方向。
- `design/m23-after.png`：顶端行 54/07 改为竖切（a 右 b 左），底端行 60/01 竖切（a 左 b 右），中间行仍横切 —— 与 @image#1 `Clipboard_Screenshot.png` 一致。
- `design/m23-before-vs-after.png`：左右并排对比；像素差 12050 / 308502（3.91%，阈值 >30/通道），差异集中在角格着色与分隔线。
- 两次页面 `pageerror` 均为空，12/12 摊位渲染，`viewBox` 一致（`1534.40 699.06 200.00 141.11` 前置对焦后为 scale 12）。

### 4.5 门禁与评审同步

- 提审分支：`feat/m23-ab-half-cells`（从 `origin/main` `942e994` 切出）。
- 评审单：`docs/reviews/phase-m23-review.md`，`status: READY_FOR_REVIEW`，`reviewed_commit` = 特性分支最新提交（见评审单 frontmatter），`tests_synced: true`。
- 与合入 `test/integration` 的改动在同一次 `git push origin test/integration` 中携带评审单；不推 `main`、不改 `supervisor_signoff`。

## R1 离线存量坐标

Node SQLite 重开旧库，检查 listBooths、planRoute 和原始行。

基于 04ade1d，修复前复现旧行 y=64.08，修复后 10 项专项通过。模拟旧坐标写入临时 SQLite，重开后同新建路线终点 y=63.8，原始行未改。未做真机升级。

`python -B -Wignore -m unittest discover -s tests -q`：有 PyMuPDF 退出码 0；无 PyMuPDF（独立 venv）首次非零未保留失败摘要，第二次 M13 530.45ms 超 500ms。未改阈值。单测、全量再次运行：['AssertionError: 525.935625191778 not less than 500.0 : 40-booth shortest plan_route took 525.94ms Ran 1 test in 0.542s FAILED (failures=1)', 'Ran 295 tests in 227.689s OK (skipped=9)']。
