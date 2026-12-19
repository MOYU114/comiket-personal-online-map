---
phase: phase-m22
specs:
  - specs/m22-list-merge-order
branch: feat/list-merge-order
integration_branch: test/integration
scope: editor
scope_exempt: scripts/sync_mobile_assets.py # 离线打包需把 /route_editor.css 改写成相对路径，见下方说明
reviewed_commit: fa834f2b829fb36c60287356f278df9d6a041b41
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T16:46:41+08:00
---

# M22 清单合并与插队排序

整单做完一次提审。规格见 [requirements.md](../../specs/m22-list-merge-order/requirements.md)，设计与交互见 [design.md](../../specs/m22-list-merge-order/design.md)，实测与截图见 [testing.md](../../specs/m22-list-merge-order/testing.md)。

## 改了什么（给 jing / Claude）

- **两张表并成一张**：右侧「参展清单 & 优先级同步表」现在是唯一一张合并表，每行有顺序、画师、展位、日期、优先级 S/A/B/C/不去、已买勾选、备注；预算、领域角色、链接、热度 ETA、选站与段锁为可折叠次要列（「紧凑 / 完整」切换）。左侧 `#itineraryList` 只留统计、警告和入场起点，不再有第二份站点表。搜索、筛选、三种排序、去勾选、优先级、备注 / 个人备忘、预算、链接、编辑、聚焦、拖拽、↑↓、选站、锁段、跨馆提示全部保留。
- **顺序就是优先级顺序**：合并表行序、`#N`、地图弹窗 `#N` 徽标、`#popMoveTo` 都由 `routeEditor.visible().steps` 推导，改序后一次 `renderAll()` 同步；默认排序为访问顺序。顺序列可直接输入数字或选「移到第 N 位」，插入后其余画师自动顺延。
- **共用一套逻辑**：新 `static/core/route_editor_list.js` 的 `destinations()` / `resolvePosition()` / `apply()` 复用 `route_groups.move`，表格数字输入、表格下拉、地图弹窗「移至」都调用它，再统一走 `route_editor_ui.move()` → `route_editor.js` 的 M20 草稿 `preview`。已有确认动线时改顺序只进草稿，可撤销 / 取消 / 确认生效，确认前 `ui.route` 不变。
- **弹窗文案统一**：`#popMoveTo` 显示「第 N 位（当前）」，其余选项统一「移到第 N 位」，不再出现「第 N 站之前 / 之后」；option 值由 0-based 站索引改为 1-based 位次（`tests/m20_browser.js` 对应一处期望由 `3` 改 `4`，语义同为落到第 4 位）。
- **跨天 / 已买 / 锁链**：只有当天动线站点可插队，全部日程视图里其它日期行显示日期但不给顺序控件；已买站与相连锁链沿用 M20 保护规则，不给目的地且禁用顺序控件，打卡仍可用。
- **手机与离线**：375px 折叠次要列并横向滚动；Web 与安卓 Capacitor/SQLite 用同一模块与 `static/route_editor.css`。

## 请重点复核

1. `static/core/route_editor_list.js`：`destinations()` 是否真的只给出 `route_groups.move` 可达的位置，锁链 / 已买 / 选区边界没有被绕过；`apply()` 的跨天二次校验是否充分。
2. 事件委托挂在 `#listContainer` 一次、`render()` 只换 `innerHTML`；`.route-step` 现在是 `<tr>`，`route_editor_ui.js` 的选站 / 锁段委托同时挂 `#itineraryList` 与 `#listContainer`，与 M20 第 3 期全屏编辑弹窗是否冲突。
3. `app.js` 只增加接线 + 早退；`renderList()` 在无模块的 vm 沙箱（既有搜索自动填充回归）里仍走原分支。
4. 公共文件改动均在 120 行内：`static/app.js` 22+15、`static/index.html` 4+2、`static/mobile.js` 2+1。`static/route_editor.css` 在集成树上与 M20 第 3 期同名文件合并为「P3 弹窗样式 + M22 合并表样式」。
5. `scope_exempt: scripts/sync_mobile_assets.py`：页面统一用 `/route_editor.css`（保留 P3 静态资源断言），离线 WebView 必须相对路径，故在离线打包脚本补一条改写。文件仅新增 1 行，属 `offline` 范围，逻辑未改。

## 实测

- 特性分支与集成树：`python3 -B -m unittest discover -s tests -q` → 特性分支 **290 tests OK**、集成树 **305 tests OK (skipped=1)**；新增 `tests/test_m22_list_merge_order.py` 5 个纯函数用例（插队顺延、首尾、越界、跨天、已买 / 锁链、只走草稿 `move()`）。
- `NODE_PATH=/private/tmp/pw/node_modules M22_SCREENSHOTS=... node tests/m22_browser.js` → `1440px HTTP + SQLite OK`、`375px Capacitor SQLite bridge OK`：一张表与 7 个主列、三处顺序同步、撤销 / 确认生效后刷新仍在、已买站禁用、全部日程跨天行不可插队、无 `pageerror` 与旧 `/api/route/order` 写入。截图在 `specs/m22-list-merge-order/design/`：1440px 与 375px 各 3 张（合并表 / 弹窗 / 草稿态）。
- `python3 scripts/agent_guard.py check-branch / check-privacy / check-spec specs/m22-list-merge-order` 均 OK；`python3 scripts/sync_mobile_assets.py` 复制 42 个文件并改写新 CSS / JS 引用。
- **既有基线问题（非本单引入）**：`tests/m20_browser.js` 在 `origin/main` 与集成树都会在 `:217` 因 `hall_entrances.js` 隐藏 `#dayOrigin` 中的 `#entrySelect` 而超时；故 M22 另用 `m22_browser.js` 覆盖完整流程。另 `test_tc_m13_08_performance_benchmark` 在并发负载下有偶发 500ms 阈值超时，单独重跑通过。

## 范围与红线

只声明 `scope: editor`，跨范围仅 `scripts/sync_mobile_assets.py`（理由如上）。未推 `main`、未改 `supervisor_signoff`、未写 `APPROVED_TERMINATE`；`reviewed_commit` 填特性分支最新提交 `fa834f2b829fb36c60287356f278df9d6a041b41`，与本次合入改动同一次推送。
