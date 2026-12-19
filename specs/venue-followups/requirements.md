# Venue 后续三项 · 当天起点、账号持久化、通行规则

[设计](design.md) · [路线图](roadmap.md) · [测试记录](testing.md) · [接口文档](../../docs/api.md) · [架构](../../docs/design/architecture.md)

## 背景与目标

`fix/hall-entrances` 已合入 `main`（`14468a6`），`hall_entrances.doors` 登记了 11 个新门位（`E1a`…`W2b`）。但「当天起点」仍读旧顶层 `entrances` / `default_entries`，手选的入口/出口只存浏览器 `localStorage`，M20 第 4 期的单向/封路通道规则尚未落地。本单在 `feat/venue-followups`（scope: venue）一次性完成三项收尾。

## 需求

| 编号 | 需求 | 用户可验证的结果 |
| --- | --- | --- |
| R1 | 当天起点新门位 | 下拉只列 `hall_entrances.doors` 中当日可用的新门（`E1a`…`W2b`），显示新命名与地标；顶层 `entrances` 名单从生产配置移除。Web、离线 Android、`/api/route`、Markdown/PDF 导出使用同一起点解析。 |
| R2 | 旧数据自动迁移 | 保存的旧起点 ID（`e1_galleria`、`e1_wall`、`e7_south`、`w12_atrium` 等）按 `hall_entrances.legacy_entries` 映射为新门位；`route_plans` 与 `static/core/route_plan.js` 的本地元数据读回时即迁移并回写，无需用户重选。非法/未知 ID 仍报错。 |
| R3 | 选择随账号保存 | 登录后手选的入口/出口（含排序）按「用户 + 届次」存在服务端，换设备/换浏览器登录可读回；未登录仍只写浏览器本地。本机已有选择而服务端为空时自动上推（本地→服务端迁移）。 |
| R4 | 通行规则（有向图） | `event_config.passage_rules` 支持 `one_way`（允许 `from→to`，禁反向）与 `closed`（双向禁行），可带 `days` / `windows` / `status` / `map_id` / `evidence`。寻路、米数、时间、站序与导出全部遵守规则；Python 与 JS 结果一致。 |
| R5 | C109 数据与只读界面 | C109 尚无有据可查的单向/封路规则，配置留 `rules: []`，不改变现有结果；界面在分馆面板以只读列表展示规则（类型、地图、日期、时段、状态、依据），不提供编辑 API，编辑入口归 editor。 |
| R6 | 文档与门禁 | 四件套 Spec、`docs/api.md`、`docs/design/architecture.md` 同步；装与不装 PyMuPDF 各跑一次全量测试；`agent_guard` 三项；公共文件每个改动不超过 120 行；提审单 `READY_FOR_REVIEW`。 |

## 范围与非目标

- 只改 `scope: venue` 及其必要接线；跨范围文件在评审单 `scope_exempt` 逐项列理由。
- 不新增真实 C109 通行规则（无官方证据不臆造），不新增底图、摊位或路网数据。
- 不实现规则编辑后台/API、不实现实时开闭监控，不改变 M20 编辑器的编辑入口。
- 不推 `origin/main`，不合 main；提审走 `test/integration` 同次推送。
- 旧客户端仍可传旧起点 ID（自动迁移），但前端不再提供旧 ID 选项。

## 验收条件

| 编号 | 场景 | 判定 |
| --- | --- | --- |
| AC1 | 配置与下拉 | `data/event_config.json` 无顶层 `entrances` / `default_entries`；`dayStartEntrances`/`day_start_doors` 三天均给出 11 个新门；默认 `E1a`/`E1a`/`E7a`；Python 与 JS 一致。 |
| AC2 | 迁移 | 保存 `e1_wall` 后读取得到 `E1a` 且落盘已更新；7 个旧 ID 全部映射；`__proto__` 等原型键在 JS 端也拒绝。 |
| AC3 | 账号持久化 | 两账号 GET/POST `/api/venue/choices` 互不串数据；按 `event_code` 分组；非法 body 400；未登录 401；离线 Provider 使用 `venue_choices:<event>` 元数据键。 |
| AC4 | 有向图 | 合成 `one_way` 时反向绕行、`closed` 时双向绕行；米数、分钟数、`plan_route` 总时长、Markdown 导出均随之变化；Python/JS 完全一致。 |
| AC5 | 规则作用域 | `event_code` 不符、`status != verified`、日期/时段不匹配、地图无路网时规则不生效；C109 空规则与未配置规则结果相同。 |
| AC6 | 只读展示 | 面板显示规则条数与「只读」字样，无写入接口、无编辑控件；所有动态文本经 `escapeHtml`。 |
