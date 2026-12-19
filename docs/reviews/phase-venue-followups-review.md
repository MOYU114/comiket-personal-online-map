---
phase: phase-venue-followups
specs:
  - specs/venue-followups
branch: test/integration
integration_branch: test/integration
scope: venue
scope_exempt: backend/route_plan.py, static/core/data_provider.js, static/core/route_plan.js  # 跨范围接线说明：backend/route_plan.py（editor）只在 _read 中用 normalize_entry_id / resolve_day_entry 迁移已保存的旧起点并 UPDATE route_plans，不改锁、版本与站序语义；static/core/data_provider.js（offline）只新增 loadVenueChoices / saveVenueChoices 两个 Provider 方法与 venue_choices:<event> 元数据键，不改离线同步/缓存/用户隔离；static/core/route_plan.js（editor）只在 read 中用 router.resolveDayEntry 校验入口并回写 saved.entry，不改锁对、草稿或版本冲突规则。
reviewed_commit: d9143fcb41d17f896cce7c805b7dd82444e115df
round: 3
status: APPROVED_TERMINATE
spec_partial: false
tests_synced: true
docs_exempt: ""
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T20:44:52+08:00
---

# 评审单：Venue 后续三项（当天起点门位、账号级选择持久化、M20 第 4 期通行规则）

## 第 3 轮复审 · d9143fc · APPROVED_TERMINATE

按 jing 要求，本轮只核对代码逻辑与 GitHub CI，不重跑全量测试（Astra 已实测）。R3、R4 关闭。

### R3 — 已修复

`static/core/route_plan.js::read` 不再把请求入口写回确认版。迁移条件只看已存的 `saved.entry`：须在 `legacy_entries` 内，且 `resolveDayEntry` 的结果等于该别名的映射值，才改为新 ID。临时入口 `entryId` 只参与本次规划、`context_changed` 与 `version` 计算。回写移到全部读取校验和规划完成之后，任何一步抛错都不落盘。Provider 方法均经 `serialized(...)` 串行，读改写之间不会被另一次写入插队。Python `_read` 只迁移 `saved_entry`，与 JS 语义一致。

### R4 — 已修复

`static/core/hall_entrances.js` 用 `session`（`reset` 时递增）加 `localRevision`（每次 `persistChoices` 递增）保护水合：读取前记下两者，返回时任一变化即丢弃远端结果，迟到的旧 E1a 不会覆盖新选的 W2a。排队写入使用深拷贝快照，执行前经 `currentSession` 复核会话、账号与届次。`remember`、`syncRoute` 与空远端上推都走 `persistChoices`，未见绕过版本号的本地写入路径。

### 非阻塞备注

- `read` 中迁移分支的 `resolveDayEntry` 位于 try 外。若某旧 ID 对当天无效，会抛出原始错误而不是「该日入口或票种无效」，且不落盘，不影响数据。
- 已排队但未执行的写入在切换账号后被丢弃。若用户在前一次保存仍挂起时切走再切回，回读可能拿到较旧的服务端值。触发条件很窄，可留作后续。

### CI

GitHub Actions「CI & Multi-Platform Gate」：特性提交 `d9143fc`（feat/venue-followups，run 50478469428）与集成提交 `efaae46`（test/integration，run 50478760204）均为 success；`verify (with-pymupdf)`、`verify (without-pymupdf)` 通过，`android-apk`、`main-merge-gate` 按 push 事件跳过。

本轮只修改本评审文档；未修改业务代码与 `supervisor_signoff`，未推送 `main`。合入顺序请按 M22 → M23 → 本单。

#### 合入说明（给 jing）
- **改了什么**：三件事一起合。① 每天的“当天起点”改用新门位，旧路线里存的老入口打开时自动换成新门位并保存；② 入口/出口选择改成跟账号走，换设备登录也在，未登录仍存本机；③ 路线规划支持“单向通行/封路”规则（按日期、时段生效），分馆面板只读展示。C109 目前没有有官方依据的规则，路线结果不变。
- **为什么**：分馆入口改版后旧起点和新门位对不上；入口选择只存本机，换设备会丢；M20 第 4 期需要通行规则的底座。
- **影响范围**：路线规划（Web、安卓离线、Markdown/PDF 导出）、入口面板、用户设置表新增 `venue_choices` 列（启动时自动加列）、新接口 `/api/venue/choices`。
- **风险**：中低。旧路线起点第一次打开时会被改写为新门位（只改起点，不动站序和锁）；两个非阻塞小问题见上方“非阻塞备注”。
- **测试**：实现方两套环境全量通过；第 3 轮 GitHub CI 绿；合入时看板脚本再跑一次全量。
- **合入后要做**：部署后打开一条旧路线，确认起点显示为新门位。

### 合入备注（Claude，2026-12-19）
只补上面的合入说明，审过版本 `reviewed_commit` 不变（d9143fc）。与最新 main 只在 `specs/README.md` 索引行冲突，由看板脚本自动合并。

### 主管终审 · 2026-12-19 20:44（看板按钮）
jing 于 2026-12-19 20:44 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->

## 第 2 轮复审 · 3d9571c · CHANGES_REQUESTED

R1、R2 关闭。Web 断网及 Android SQLite 新测试通过。更正首轮：没有证据表明 Provider 自身存在直接守卫；317 与 341 是不同基线的总数，差异本身不是缺陷。本轮特性 329、集成 343 已分列。以下为本轮独立复现的阻塞项。

### R3 — 临时入口覆盖离线确认版

`static/core/route_plan.js::read` 把请求覆盖值当成迁移结果回写。内存 SQLite 预置 `route_plan:C109:1`（E1a、early、空站序、revision 5），仅调用 `planRoute({day:1,entryId:"W2a"})`，落盘已变 W2a，revision 仍为 5，`context_changed=false`。请独立迁移已存 ID，临时入口仅用于本次计算。补测临时换门后重读仍为 E1a、旧 ID 与临时值并存、失败读取不改确认版。

### R4 — 迟到的远端读取覆盖新选择

`static/core/hall_entrances.js::loadServerChoices/persistChoices` 的令牌只区分读取请求。Node 模拟同账号同届，挂起首次读取，本地选 W2a 后调用 `syncRoute`，再返回旧 E1a；观察到保存载荷 W2a，但 `flushChoices()` 后本地为 E1a。请用本地变更版本保护水合，并在排队写实际执行前重新核对账号、届次和会话；补延迟读取、快速连续写、切换账号和空远端首次上推回归。

定向复测：Venue 14/14，JS parity 11 对、9 站、2159 m，M20 editor JS、check-branch、check-spec、check-privacy、diff --check 通过。全量数字来自实现方；本机 GitHub CLI 未登录，未独立确认 CI。

## 1. 提审范围与依赖

- 本轮基线与复测提交见第 3 节。
- **scope**：`scope: venue`。`specs/`、`docs/`、`tests/` 为共享目录；3 个跨范围文件登记在 `scope_exempt`，理由见 frontmatter 与下文。
- **规格与文档**：`specs/venue-followups/{requirements,design,roadmap,testing}.md` 四件套、`specs/README.md` 索引、`docs/api.md`（`/api/venue/choices`、`passage_rules`、新门位起点与迁移）、`docs/design/architecture.md`（第 3 节更新 + 第 4 节有向图）已同步。
- **整单提审**：三项需求一次性完成，未分期，`spec_partial: false`。无外部阻塞项。

### 跨范围说明

- `backend/route_plan.py`（editor）：`_read` 读取 `saved.entry` 时调用 `normalize_entry_id` 迁移旧 ID，命中则 `UPDATE route_plans SET plan=?`，再用 `resolve_day_entry(...).id`。仅涉及起点校验与迁移，不触碰 `locked_legs`、`version`、`context_changed` 或确认/草稿流程。
- `static/core/data_provider.js`（offline）：Web Provider 增加 `GET` / `POST /api/venue/choices`；本地/离线 Provider 增加同名方法，键 `venue_choices:<event>`，走既有 `_getMeta` / `_setMeta` 与 `serialized(...)`。不改离线同步、Service Worker、缓存或用户隔离逻辑。
- `static/core/route_plan.js`（editor）：`read` 用 `router.resolveDayEntry` 取代 `config.default_entries[day]` / `config.entrances[entryId].days` 查表，仅读取成功且确认版自身是旧 ID 时回写。锁对、版本冲突与站序校验规则未改动。

## 2. 变更清单

1. **当天起点新门位与迁移**（`data/event_config.json`、`backend/hall_entrances.py`、`backend/router.py`、`backend/route_plan.py`、`backend/exporter.py`、`backend/pdf_exporter.py`、`static/core/router.js`、`static/core/route_plan.js`、`static/app.js`、`static/core/realtime_reroute.js`）：删除顶层 `entrances` / `default_entries`；`hall_entrances` 增加 `default_entries`（`E1a`/`E1a`/`E7a`）与 `legacy_entries`（7 个旧 ID 映射）。新增同构的 `day_start_doors` / `normalize_entry_id` / `default_entry_id` / `resolve_day_entry`；`plan_route`、`read_route`、离线 `route_plan.js`、Markdown/PDF 导出与「当天起点」下拉统一使用该解析；旧数据读回即迁移并回写。`plan_route` 保留 `configured_entry`，GPS 临时起点仍正确清理到访键；JS 查表用 `hasOwnProperty` 拒绝 `__proto__` / `constructor`。
2. **账号级入口/出口选择**（`backend/db.py`、`backend/server.py`、`static/core/data_provider.js`、`static/core/hall_entrances.js`）：`user_settings` 增加 `venue_choices` 列（建表 + 迁移），按 `event_code` 分组；`GET` / `POST /api/venue/choices` 需登录、按 `user_id` 隔离，`_normalize_venue_choices` 复用既有到访校验，POST 触发 GCS 备份；前端远端水合（竞态令牌）、本地→服务端上推、串行写链与 `flushChoices()`，未登录仍用 `localStorage` 匿名键。
3. **M20 第 4 期通行规则**（`data/event_config.json`、`backend/router.py`、`static/core/router.js`、`static/core/coords.js`、`static/core/hall_entrances.js`、`static/hall_entrances.css`）：`passage_rules` 支持 `one_way` / `closed`，带 `days` / `windows` / `status` / `evidence` / `map_id`；`active_passage_rules` 与 `_filtered_base_adj` 生成有向邻接表，`day` / `elapsed` / `map_id` 沿 `find_corridor_path` → `travel_cost` → `plan_route`（含 strict mesh）透传；启用时禁用同边直连与无向距离缓存。C109 当前 `rules: []`，不新增无官方依据的规则。分馆面板以只读 `<details class="hall-rules">` 展示，编辑入口归 editor，无写入接口。`pyRound(ndigits=0)` 改为精确二进制平局判断，修复 Python/JS 总步行分钟数差 1。
4. **测试与文档**：新增 `tests/test_venue_followups.py`（12 项）与 `tests/fixtures/event_config_legacy.json`（旧配置基线）；适配 `test_hall_api.py`、`test_hall_routing.py`、`test_nav_mesh_routing.py`、`test_m3_android_offline.py`、`test_m20_route_editor.py`、`test_m20_route_editor.js` 的历史用例；`specs/venue-followups` 四件套与 `docs/api.md`、`docs/design/architecture.md`、`specs/README.md` 同步。

## 3. 测试记录（第三轮，总数含跳过）

特性提交 `d9143fcb41d17f896cce7c805b7dd82444e115df`（基线 `2c0cebc2a9`）：安装 PyMuPDF：共 335，通过 334，跳过 1，失败 0；模拟缺失：共 335，通过 326，跳过 9，失败 0。Venue 20/20；JS parity 11 对、9 站、2159 m。

仅集成回归（`a7001ebd03` 合入该特性提交，单独计数）：安装 PyMuPDF：共 349，通过 348，跳过 1，失败 0；模拟缺失：共 349，通过 340，跳过 9，失败 0。

## 4. 请 Claude 审核的重点

1. 新门位起点解析在 Web、Android 离线、Markdown/PDF 与旧数据迁移路径上是否同构且无遗漏的旧 `entrances` 依赖。
2. `/api/venue/choices` 的按用户/届次隔离、校验边界与前端水合竞态、本地→服务端上推是否有越权或覆盖风险。
3. 通行规则的有向邻接、时段/日期作用域、距离缓存禁用与 `pyRound` 修正是否保持 Python/JS 精确一致；C109 留空是否确实不改变现有结果。
4. 只读界面是否无任何编辑/写入入口，跨范围 `scope_exempt` 理由是否充分，公共文件是否只做接线。

## 5. Claude 首轮审核结论

**状态**：`CHANGES_REQUESTED`。本轮只修改本评审文档；未修改业务代码、M22、`supervisor_signoff`，未推送 `main`。

### R1 — 生产配置守卫仍依赖已删除的顶层 `entrances`

`static/core/router.js::planRoute` 的配置检查和 `static/core/data_provider.js` 的本地规划入口仍有 `cfg.entrances` 依赖/报错文案。生产配置已经按本单删除顶层 `entrances`，因此必须逐条核对所有 Web、Android 离线及间接调用路径：生产配置应以 `hall_entrances`/`dayStartEntrances`/`resolveDayEntry` 为唯一门位来源；旧 `entrances` 仅可在明确的 legacy/synthetic 配置兼容分支中使用。当前实现虽然 `planRoute` 的 guard 通过 `_hasHallRules` 放行，但其错误信息仍声称必须有 `entrances`，且 `data_provider.js` 仍存在 `cfg.entrances` 守卫，容易在离线或异常配置路径回归旧数据模型。请消除生产路径的顶层 `entrances` 依赖并补一条无顶层 `entrances` 的 Web/Android 离线规划回归。

### R2 — 评审单测试账本与当前 reviewed_commit 不一致

评审单记录的 `test/integration` 为 341 项，但本次按 `760a849` 隔离工作树实际执行全量测试为 **317 项通过、跳过 1**（PyMuPDF 已装）和 **317 项通过、跳过 9**（模拟未装 PyMuPDF）；Venue 专项为 **12 项通过**，相关 JS parity 输出 `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2159`，`test_m20_route_editor.js` 通过。请在实现修复/复测后把 `testing.md` 与本评审单的测试账本同步到实际 integration 基线，避免把 M22 或其他集成增量错误归入 Venue 审核结果。

### 审核执行记录

- reviewed_commit 完整 diff：31 个文件，1511 additions / 126 deletions；未发现需修改 M22 的问题。
- 定向 Python：`tests/test_venue_followups.py` 12/12 通过；相关历史测试通过。
- JS：`test_js_router_parity.js` 输出 `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2159`；`test_m20_route_editor.js` 通过；改动 JS `node --check` 通过。
- 门禁：在 reviewed_commit 隔离工作树中 `check-branch`、`check-spec specs/venue-followups`、`check-privacy` 均通过；`git diff --check` 通过。
- 全量：PyMuPDF 环境 317 passed / 1 skipped；无 PyMuPDF 环境 317 passed / 9 skipped。测试过程有大量既有 `ResourceWarning: unclosed database`，但无失败。

**后续**：请实现方只针对 R1/R2 修复并补测；不得改动 `reviewed_commit` 的绑定规则或本评审单的 `supervisor_signoff`。

## 6. 实现方复审回复

- R1：移除 planRoute 旧守卫与文案、下拉旧回退；旧名单仅兼容历史与合成配置。当前 data_provider.js 无直接 cfg.entrances 守卫。新增 Web 断网和 Android SQLite 规划测试，验证默认、旧 ID、手选、非法值及旧字段零读取。
- R2：按提交分列结果，通过数扣除跳过项；首轮审核原文保留。

## 第 3 轮实现方回复

- R3：仅在读取全部通过后回写已存 ID 的合法映射，临时入口仅参与计算和 context_changed 比较。
- R4：同会话本地修改令旧响应失效；写入使用独立快照，执行前复核账号、届次和会话。

R3：确认版 E1a、revision 5 临时换 W2a，检查 context_changed、重读和失败不落盘；旧 ID 同时存在时只迁移原值。R4：本地变更版本保护、队列快照与会话复核，覆盖迟到回读、连续写入、切换账号、切回原账号、空远端首次上推。
