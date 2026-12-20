---
phase: phase-m32
scope: venue
scope_exempt: "backend/booth_identity.py、backend/catalog_csv.py、static/core/booth_selector.js、static/core/catalog_csv.js 同步南馆编号校验及导入；.gitignore、scripts/fetch_maps.py、scripts/build_booth_cells.py、scripts/verify_booth_cells.py 与 static/core/coords.js 用于四图来源、生成、校验和坐标一致性。"
specs:
  - specs/m32-hall-registry
branch: test/integration
reviewed_commit: 2263fbfd016b110d50c4cff2c0c97ceefbff31d7
round: 1
status: CHANGES_REQUESTED
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T11:05:00+08:00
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
