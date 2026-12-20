---
phase: phase-m32
scope: venue
scope_exempt: "backend/booth_identity.py、backend/catalog_csv.py、static/core/booth_selector.js、static/core/catalog_csv.js 同步南馆编号校验及导入；.gitignore、scripts/fetch_maps.py、scripts/build_booth_cells.py、scripts/verify_booth_cells.py 与 static/core/coords.js 用于四图来源、生成、校验和坐标一致性。"
specs:
  - specs/m32-hall-registry
branch: test/integration
reviewed_commit: d7ad151dbaa643eea15661a78fb1ddd21351c354
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T12:02:31+08:00
---

# M32 C109 四图注册与南馆摊格

基于 f7396a5f401b5c77f07073d84353040c95ea21c7，无未合入功能依赖。第四页南馆 900 格，前三图保留 4701 格。请核对四图显示、编号缺口、导入和 M30 区域兼容。M33 路网与 M36 离线缓存另验。

详见 specs/m32-hall-registry/testing.md。补测试记录后在上述 reviewed_commit 重跑 COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 两环境全量通过，保留 40 摊 <500ms；GitHub verify 两环境成功（155944707037、155944706921）。未附双端截图。架构及 API 文档已同步，未修改部署依赖。

## Claude 评审 · Round 1（reviewed_commit 2263fbf，对照 main 90181d8 与 docs/constitution.md）

结论：**CHANGES_REQUESTED**。南馆数据本身没问题，阻断项只有一个：南馆摊位会让路线计算崩溃。

### 场馆数据核对（通过）
对照官方 `C109Map_all_B4.pdf` 第 4 页（`.m32-check/page-0004.png`）逐列核对：南1 为 t s r q p o n m l k，南2 为 j i h g f e d c b，外墙 a 1–54 横跨两馆；各列格数 t/s/r/q/p/o/h/i=44、n/m/l/k/j/d/c/b=46、g/f/e=42，与 `EXPECTED_BLOCK_COUNTS_C109` 和 `booth_cells_C109.json` 一致，共 900 格，无缺号、无虚构。抽查 `南2b1`→(91.8, 64.5)、`南1q5`→(26.55, 57.88)，与图上位置吻合。`fallback_blocks` 的南1/南2 划分也与官方图一致。小写区块只在展馆为「南」时启用，东7 大写 A–Z 不受影响，双端 coords、booth_selector、catalog_csv 改法一致。

### R1（必须修）：南馆摊位让路线计算崩溃或算出 NaN
- `event_config.json` 的 `corridor_grids.s12` 只有 `xs`/`ys`，缺 `scale_x`/`scale_y`。南馆还没有路网（`nav_graph_C109.json` 只有 e123/e7/w12，按契约归 M33），所以 `backend/router.py:1085` 走网格估算，读 `grid["scale_x"]` 直接 `KeyError`。
- 实测：同一天选两个南馆摊（`南2b1`、`南2b20`）调用 `router.plan_route` 抛 `KeyError: 'scale_x'`，即 `GET /api/route` 返回 500，这一天整条路线都出不来。前端 `static/core/router.js:1612` 同样读 `grid.scale_x`，得到 `undefined`，距离和时间变成 NaN，不报错但显示错误。
- 修法（二选一，务实即可）：
  1. 按官方图比例给 s12 补上 `scale_x`/`scale_y`（与其他馆同一套「每 1% 多少米」的口径），让南馆在 M33 路网到位前按网格估算，并在路线上标「估算」（宪章原则 3）；或
  2. M32 先不写 `corridor_grids.s12`，并让双端 router 在某图既无路网也无网格时明确提示「南馆路线暂不可用」，不能用 20 米兜底的假距离。
- 两种都要补回归：同一天 ≥2 个南馆摊、南馆加东7 混排，服务端和前端都不报错、不出 NaN。

### 建议（不阻断）
- `e123/e7/w12` 的 `width/height` 由 1800×1270 改为 1031.81×728.504。主地图、编辑器、回放都固定按 1800×1270 世界坐标绘制，只有 `renderMiniBoothPreview` 读配置宽高，比例相同所以不错位，只是预览最小框 150 相对变大。建议在 docs/architecture 里写明「配置宽高仅表示底图原尺寸，世界坐标仍为 1800×1270」，避免后人混用。
- 总览图 `OVERVIEW_ZONES.s12` 放在左上（与東7 同列）。实际南馆紧邻西馆南侧，示意位置可以挪到西馆一侧，方便现场认路。
- 还有几处写死三图的列表未包含 s12：`route_playback.js:23 VALID_MAP_IDS`、`route_editor_ui.js:290`、`router.js:1166 HALLS`、`backend/hall_entrances.py:59`。属于路网、编辑器范围（M33/M34），合入后由对应单补齐即可，这里只登记。

### 合入与 rebase
- `reviewed_commit` 2263fbf 与当前 main 在 `docs/design/architecture.md` 冲突（main 已拆到 `docs/architecture/`）。分支上的 c354cf7 已合入 main 并把设计迁到 `docs/architecture/booth-data.md`，修复轮请把 `reviewed_commit` 更新到包含该合并的新提交。
- 用 `git merge-tree` 试合：M31 与 M32、M32 与 M35 均无文本冲突。M31 先合入后，M32 需 rebase/合并最新 main 再复审。M31 的 `canPlan()` 会把缺路网的 s12 判为 error 并停掉当天规划，与本单 R1 的选择要一致（选方案 1 时，`graphStatus` 应允许「无路网但有网格估算」的图继续规划）。

## Claude 复审 · Round 2（reviewed_commit 65cf367，已包含 main 8c8c07e 与 M31 8f508b6）

结论：**APPROVED_TERMINATE**。

说明：开发方的修复和测试已推到 `feat/m32-hall-registry`（7271b48 修复，65cf367 只补 testing.md），但没有把本单改回 `FIXED_READY_FOR_REVERIFY`。按编排方要求，复审直接针对 65cf367 进行，`reviewed_commit` 与 `round` 由审核方同步更新。

- **R1 已修（采用方案 2）**：`event_config.json` 不再放不完整的 `corridor_grids.s12`，改为在 `maps.s12` 上声明 `route_optional_when_missing`。南馆没有合法路网（节点、边、`scale_x/scale_y` 都有效）时，双端 router 把南馆摊移出本次规划，并加一条警告「南馆路线暂不可用，南馆摊位已保留在清单中」，不会用 20 米之类的假距离兜底。实测 65cf367：同一天两个南馆摊，服务端和前端都返回空路线和这条警告，不再 `KeyError` 或出现 NaN；南馆和東7混排时，两端都只排東7两站，警告一致。用户自定站序（`ordered_ids`）先按完整清单校验再剔除南馆，不会因此报「站序不完整」。
- **与 M31 的配合**：`pwa_startup.js` 的 `inspect()` 只对配置声明可缺的 s12、且路网里完全没有该图时返回 `missing`。`canPlan()` 忽略 `missing` 的图，其他馆照常规划，提示条显示南馆说明。其他馆路网损坏仍返回 `error` 并拦截，没有放宽。编排方提到的「南馆缺图把東7也拦住」已修复。
- CI 50574012503、50575222363 双环境通过。
- **已知、不阻断**：本机 40 摊严格基准 568.11 ms，超过 500 ms，CI 通过。testing.md 已如实记录，未改阈值。按编排方意见，不作为本单阻断，后续由性能专项跟进。

### 合入
- M31 已经合入 main（PR 11，7df6592）。M32 和最新 main 只在 `docs/reviews/phase-m31-review.md` 上有修改/删除冲突（M32 分支在合并 M31 时排除了评审文件）。合入脚本以 main 上的评审单为准即可，代码文件没有冲突。
- 第 1 轮登记的三图写死列表（`route_playback.js`、`route_editor_ui.js`、`router.js HALLS`、`hall_entrances.py`）仍由 M33/M34 补齐。

### 同步 main（jing 要求审核方解冲突）
M31 合入 main 后，M32 与 main 在 `docs/reviews/phase-m31-review.md` 上有修改/删除冲突。审核方在 `feat/m32-hall-registry` 上合并 main 7df6592（d7ad151），冲突文件取 main 版本。这次合并只带入 main 上的 M31 评审单和 `specs/archive/m31-field-startup` 归档，以及 `specs/README.md` 索引，没有代码变化。`reviewed_commit` 因此更新为 d7ad151。

### 主管终审 · 走 GitHub PR（2026-12-20 12:02 开单）
合入脚本把本单做成 PR（分支 `merge/phase-m32`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
