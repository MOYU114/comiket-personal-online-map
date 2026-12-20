---
phase: phase-m35
specs:
  - specs/m35-day-itinerary
branch: test/integration
reviewed_commit: 571e4737972075b358bae161896999e30ac55609
round: 1
scope: editor
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
spec_partial: false
docs_exempt: "仅扩展架构文档已列出的 route_groups 双端模块并接线，未新增模块、服务接口或部署依赖。"
release_revision: ""
release_url: ""
updated_at: 2026-12-20T10:48:10+08:00
---

# M35 当日多馆行程

以 f7396a5f401b5c77f07073d84353040c95ea21c7 为基线，无待审功能依赖。按当日站序合并连续同图段，保留回馆与纯端点段；有向转场只累加已知耗时。旧路线可从 steps 独立生成摘要，不修改寻路和草稿。请核对端点去重、跨天隔离、回馆和未知耗时提示。

严格串行 COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 两环境各 47 模块通过（25/22 秒），CI 50535286718 两环境通过。历史 40 摊超限 1110.17、788.14、918.70ms 详见 specs/m35-day-itinerary/testing.md，保留 <500ms。Node 旧路线 w12→e7→w12 验证返回提示和切日隐藏；未实机核验，未附双尺寸截图。

## Claude 评审 · Round 1（reviewed_commit 571e473，对照 main 90181d8 与 docs/constitution.md）

结论：**APPROVED_TERMINATE**。

### 宪章原则 2（不自动重排）核对：通过
- `planDay` / `plan_day` 只按传入的 `ordered_ids` 顺序切段，不排序、不调用 router 或 `planRoute`，不改输入。
- `daySummary` 只读取 `routeEditor.visible()` 已有路线的 `steps` 顺序生成摘要，`renderItinerary()` 里没有新增任何规划或请求。M35 本身不会触发自动重新规划。
- 原有的自动规划入口（启动时 `GET /api/route?mode=smart`、`data_provider` 离线 `routes[day] || planRoute`）在 M35 之前就存在，留给路线显示 v3 需求处理。

### 逻辑核对
- 双端一致：Python `floor(mins*60+0.5)` 与 JS `Math.round` 对非负数结果相同；布尔、NaN、无穷、负数都按「未知」处理；端点摊位去重、终点摊位固定在最后、lane 端点单独成段，Python 单测与 Node 对拍一致。本地复跑 `tests.test_m35_day_itinerary` 通过。
- 未知耗时不计为 0，摘要单列「耗时未知，未计入」，符合原则 3。实测 e123→e7→e123→s12 输出「返回東1・2・3」和「跨馆至s12 · 耗时未知」，正确。
- 摘要用 `textContent` 与 `escapeHtml` 写入，无注入风险；`route.day` 与当前日不符时隐藏，切日不串。

### 建议（不阻断）
- `renderItinerary` 出错时提示「当日行程数据不完整，请重新规划」。出错的原因多是摊位缺 `map_id`，重新规划解决不了，建议改成「部分摊位缺少位置，请检查摊号」，也避免引导用户去点「重新规划」覆盖自己排好的顺序。
- M32 合入后 `zone_transfers` 还没有 s12 相关条目，南馆转场会显示「耗时未知」。这是正确行为，补数据时请以官方场馆导览为准。

### 合入顺序与冲突
`git merge-tree` 试合：M35 与当前 main、与 M31、与 M32 均无文本冲突，可独立合入 main；建议仍按 M31 → M32 → M35 顺序合，M35 前两单合入后无需改代码。

### 主管终审 · 走 GitHub PR（2026-12-20 10:48 开单）
合入脚本把本单做成 PR（分支 `merge/phase-m35`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
