---
phase: phase-m20-p3
specs:
  - specs/m20-route-editor
branch: feat/m20-editor-ui
integration_branch: test/integration
scope: editor
reviewed_commit: 9bfd9b5a1e0960997dafd58b33f00f4d79992f84
round: 3
status: APPROVED_TERMINATE
spec_partial: true
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T18:15:32+08:00
review_override: "jing 2026-12-19T18:15:32+08:00 (owner override, no Claude approval; status was FIXED_READY_FOR_REVERIFY)"
---

# M20 动线编辑 · 第 3 期（全屏编辑弹窗、拖拽绕行、泳道与地图叠加）

## 1. 提审范围与依赖

- **功能分支基线**：`feat/m20-editor-ui` 原从 `origin/main`（`51145e7`）切出，首轮审核提交 `7d353b247acaceacfc5a3e482d1d7387749bd69c`。按 R1 评审的必须修改项，已先 **rebase 到最新 `origin/main` `942e994`**（其中已含 `fix/hall-entrances` 合入 `14468a6`），再在同一分支修复，本单当前审核最新提交 **`571c93a51a0ac7fcb661d9d2f49d43a4f111c7e4`**。rebase 后前序提交：`97cafc6` 规格、`65e4f1e` 实现、`c8dc55e` 实测截图、`3640a29` 浏览器测试兼容 hall 隐藏起点下拉、`ed246b1` 暂合实测记录，修复提交 `571c93a`。
- **依赖与合入顺序**：按主管指示，不等 `fix/hall-entrances` 合入 `main` 先提审；R1 后 hall 修复已进 `main`（`942e994`），本次按评审要求 rebase 完成，仅 `static/index.html` 的 CSS 引用处冲突，同时保留 `offline.css`、`hall_entrances.css` 与 `route_editor.css`。`test/integration` 亦含 M17 PWA Phase 1 的最终集成（`82c0068`），本轮修复以合并提交 `354feb7` 合入。 venue 的入口、出口、馆间连接、单行/封路/隔离带仍归 `fix/hall-entrances`，编辑模块只读取其路线结果。
- **scope**：`scope: editor`。相对 `origin/main` 的公共文件改动行数均低于 120 行上限：`static/app.js` 8 行、`static/index.html` 31 行、`static/styles.css` 0 行；编辑弹窗与叠加样式全部放在新文件 `static/route_editor.css`。未修改 `data/event_config.json`、`backend/router.py`、`static/core/router.js`、`static/core/map_viewport.js`、`static/core/data_provider.js`。
- **规格**：`specs/m20-route-editor/{requirements,design,roadmap,testing}.md` 已同步第 3 期 P3-AC1～P3-AC7 及 R1～R3 修复实测；`docs/api.md` 的 `manual_paths` / `waypoints` 说明已改为「服务端按 waypoints 重生 pts、逐段校验不穿格、重算里程与时间」；`docs/design/architecture.md` 更新 M20 第 1～3 期模块说明。`tests_synced: true`。

### 变更清单

1. **全屏编辑弹窗与手机底部抽屉（P3-AC1）**：`static/core/route_editor_ui.js` 打开 `#routeEditorModal` 全屏弹窗，把地图、草稿条、编辑控件与站序列表移入弹窗（桌面左地图、右 390px 侧栏；≤767px 地图在上、46dvh 底部抽屉可折叠）；主页面不保留编辑面板，关闭/取消/保存/Esc 后恢复原占位与地图。主页面 `#btnRouteEdit` 与列表调序仍可进入编辑。
2. **手绘途经点与吸附（P3-AC2）**：新增 `static/core/manual_route_editor.js` 与 `static/core/route_editor_map.js`。从 M13 导航图合并共线边得到可走泳道，拖动时实时吸附（拒绝落进摊位格内部）；`addWaypoint` / `moveWaypoint` / `removeWaypoint` 自动补齐直角拐弯并维护 `waypoints` 与完整 `pts`；支持地图点选或列表单选 A → B、拖动线段添加途经点、拖动圆点移动、逐点删除、双击删除与「恢复本段最短」。拖动中仅显示临时虚线预览，松手才提交只读预览；锁定段拦截改线。三个策略按钮只点击时生成初稿，不再自动重排，移除「探索优先」按钮。
3. **后端与离线同构校验**：`backend/route_plan.py` 与 `static/core/route_plan.js` 校验 `manual_paths`（当前顺序有向相邻站点、同图、2～64 点、0～100 有限坐标、轴对齐直角折线、途经点落在折线上且 ≤32 个），`_read` / `draft` 应用手绘段并随方案保存；`static/core/route_editor.js` 仅在存在手绘或显式传入路径时提交 `manual_paths`，`changes()` 把手绘变化计入待确认。
4. **摊位格与动线叠加（P3-AC3）**：显示摊位格或进入编辑时，按区块生成 Catalog 风格着色格路径（`editor-cell-block`），插入在用户摊位半格层与动线层下方；用户已选摊位继续用 Catalog 半格色/序号覆盖。主地图勾选「显示摊位格」也会即时渲染叠加。
5. **区块假名、泳道两侧与灰色隔断（P3-AC4）**：`manual_route_editor.js` 以格子级邻接为每条泳道两侧各生成一次区块假名（含侧道，同区块不重复）；地图叠加 `.lane-block-label` 标注左右/上下两侧区块，相邻区块间生成 `.block-separator` 灰色隔断格带。
6. **底图透明度（P3-AC5）**：`renderMap` 底图 `<image>` 读取 `ui.mapOpacity`，默认 `0.55`；「规划设置」新增 `#plannerMapOpacity` 滑块，实时写入 `localStorage`（`cmk_map_opacity`），主地图与弹窗地图共用，刷新后保持。
7. **双向分线显示（P3-AC6）**：编辑模式按 `preferred_side` 画双向平行示意线与方向箭头：左行优先时竖直通道左线 ↑、右线 ↓，横向通道上线 →、下线 ←；右行优先后成对交换。切换只重绘箭头/示意线，不重排站点、不改里程。单行、封路、隔离带、局部靠侧与出口/馆间连接未在本期自行建模，归 venue；编辑地图跳过 `.route-exit-seg`，弹窗摘要读取末站 `departure.label`（venue 字段）或旧 `route.exit.label`。
8. **测试与截图**：新增 `tests/test_m20_phase3.py`（几何/吸附/标签/隔断、后端手绘预览确认与校验、离线 Provider 往返、静态资产与 CSP 检查）、`tests/test_m20_phase3.js`（离线手绘队列/确认/清空与核心编辑器 payload）；扩展 `tests/m20_browser.js` 覆盖 1440px 与 375px 的弹窗布局、抽屉折叠、泳道分线切换、拖拽途经点/移动/删除/恢复最短、主地图摊位格叠加、透明度滑块与持久化。截图见 `specs/m20-route-editor/design/phase3-modal-1440.png`、`phase3-modal-375.png`（均使用虚构测试数据）。

## 2. 实测记录

使用虚构清单、临时账号与临时 SQLite；未使用真实数据。环境：Python 3.13.12、Node 22.22.2、Playwright 1.62.1（本机 Chrome，安装在临时目录并通过 `NODE_PATH` 指定）。

| 命令 | 结果 |
| --- | --- |
| `python3 -B -m unittest discover -s tests`（功能分支 `7d353b2`，不装 PyMuPDF） | **264 项通过，0 失败，8 跳过**（PDF 依赖测试按设计跳过） |
| `PYTHONPATH=/tmp/pymupdf python3 -B -m unittest discover -s tests`（功能分支，装 PyMuPDF） | **264 项通过，0 失败，1 跳过** |
| `NODE_PATH=… node tests/m20_browser.js`（功能分支） | `1440px HTTP + SQLite OK`、`375px Capacitor bridge + SQLite OK`、`1440px phase3 modal/lanes/waypoint/opacity OK`、`375px phase3 modal/lanes/waypoint/opacity OK`；离线端无 `/api/` 请求 |
| `python3 -B -m unittest discover -s tests`（`test/integration` 暂合树 `0852f74`，含 hall `2101a1c` 与 M17 PWA，不装 PyMuPDF） | **296 项通过，0 失败，9 跳过** |
| `NODE_PATH=… node tests/m20_browser.js`（`test/integration` 暂合树） | 同上四项全部 OK（关闭浏览器后服务端断开的 BrokenPipe 日志属正常退出噪声） |
| `node --check` 检查 `static/app.js`、`static/core/manual_route_editor.js`、`static/core/route_editor_map.js`、`static/core/route_editor_ui.js`、`static/core/route_editor.js`、`static/core/route_plan.js`、`tests/m20_browser.js`、`tests/test_m20_phase3.js` | 全部通过 |
| `python3 -B scripts/agent_guard.py check-branch` / `check-spec specs/m20-route-editor` / `check-privacy` | 全部 OK |

**R1～R3 修复后复测**（功能分支 `571c93a`，rebase 到 `origin/main` `942e994`；集成树 `354feb7`；同样为虚构清单、临时账号与临时 SQLite）：

| 命令 | 结果 |
| --- | --- |
| `python3 -B -m unittest discover -s tests`（功能分支，不装 PyMuPDF） | **291 项通过，0 失败，9 跳过** |
| `PYTHONPATH=/tmp/pymupdf python3 -B -m unittest discover -s tests`（功能分支，装 PyMuPDF） | **291 项通过，0 失败，1 跳过** |
| `python3 -B -m unittest discover -s tests`（`test/integration` 合并树 `354feb7`，含 M17 PWA 与 venue） | **300 项通过，0 失败，8 跳过** |
| `NODE_PATH=… node tests/m20_browser.js`（功能分支与集成树各一次） | 均为 `1440px HTTP + SQLite OK`、`375px Capacitor bridge + SQLite OK`、`1440px phase3 modal/lanes/waypoint/opacity OK`、`375px phase3 modal/lanes/waypoint/opacity OK`；离线端无 `/api/` 请求 |
| `node tests/test_js_router_parity.js` | `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2152` |
| `node --check` 逐个检查编辑器/路由/浏览器测试脚本；`git diff --cached --check` | 全部通过 |
| `python3 -B scripts/agent_guard.py check-branch` / `check-spec specs/m20-route-editor` / `check-privacy` | 全部 OK |
| 公共文件改动行数（相对 `origin/main` `942e994`） | `static/app.js` +5/-3（8 行）、`static/index.html` +31、`static/styles.css` 0 行（均 ≤120） |

详细实测与新增回归覆盖见 [specs/m20-route-editor/testing.md](../../specs/m20-route-editor/testing.md) 末尾「第 3 期 R1～R3 修复实测」一节。

## 3. 请 Claude 重点核对

- **弹窗与响应式**：桌面左地图右草稿栏、375px 底部抽屉；主页面无编辑面板；保存/取消/关闭/Esc 后地图与列表回原位；旧草稿/切日/失败保留逻辑未回归。
- **手绘校验（R1 后）**：`manual_paths` 只接受有向相邻站点、同图、有限坐标与落在泳道上的途经点；`pts` 由服务端/离线 Provider 按 `waypoints` 用 M13 路网最短路重新生成并逐段校验不进入摊位格内部；Python 与离线 Provider 同构；省略/显式 `[]` 与保留相邻手绘段的语义；确认后重开保留、清除恢复自动最短。
- **绕行代价（R3 后）**：手绘后本段 `leg_meters` / `leg_mins`、后续 `eta_min` / `leave_min`、全天里程/时间/结束时刻同步变化，清除手绘后回到原值；草稿条显示 `+N m`。
- **拖拽交互**：地图点选/列表单选、线段拖出途经点、移动/删除/恢复最短、锁定段拦截、拖动中不写草稿；三策略只作初稿，切左右行不重排。
- **叠加与标签**：着色格在摊位半格与动线下方；吸附不落进摊位格；每条过道两侧区块假名只标一次（侧道也标）、同区块不重复；灰色隔断；透明度默认与持久化。
- **双向分线**：左行/右行切换只交换分线方向，不改站点顺序与里程；单行/封路/隔离带与出口/馆间连接仍归 venue，`data/event_config.json` 无本期新增。
- **与 hall/M17 暂合**：`static/index.html` 冲突仅 CSS 引用合并；`route_editor_map.js` 跳过 `.route-exit-seg`；`m20_browser.js` 起点选择用 `change` 事件兼容 hall 隐藏 `#entrySelect`；功能分支与暂合树测试均通过。
- **分期**：M20 第 4 期（探索优先、实走记录等）未做，`spec_partial: true`，请勿归档 `specs/m20-route-editor`。

## 4. Antigravity 修复回复区

状态改为 `FIXED_READY_FOR_REVERIFY`，`reviewed_commit` 更新为功能分支修复提交 `571c93a51a0ac7fcb661d9d2f49d43a4f111c7e4`。已先 rebase 到最新 `origin/main` `942e994`（hall 修复已合入），再在 `feat/m20-editor-ui` 上修复，与代码在同一次推送里推到 `test/integration`（合并提交 `354feb7`）。`supervisor_signoff` 未改动，未推 `main`。

### R1 · 自动补拐弯穿摊 → 改为 M13 路网最短路拼接 + 双端校验

- `static/core/manual_route_editor.js` 的 `buildPath` 不再用 `appendConnection` 直角硬连：按「起点 → 各途经点 → 终点」逐段调用 `ComiketRouter.traceLeg`（即与自动最短同一套 `_find_nav_mesh_path`）求 M13 路网最短路后拼接；`dropBacktracks` 只去短距离附着尖刺（<0.8 底图单位），真实绕行折返保留。`snapPoint` 在合并泳道无候选时回退投影到真实 M13 边（容差 6），仍失败的自由点由 `addWaypoint` / `moveWaypoint` 直接拒绝，不再产生 `axis: free` 的途经点。
- `backend/route_plan._manual_paths` 与 `static/core/route_plan.manualPaths` 把客户端 `pts` 只作格式/范围/不穿格检查，**按 `waypoints` 重新生成规范 `pts`**（起点与各途经点、终点之间逐段最短路，2～64 点、2 位小数），逐段用障碍矩形（覆盖全部官方摊位格）的 Liang–Barsky 校验不进入摊位格内部；`waypointOnLanes` / `_waypoint_on_lanes` 校验途经点落在可走泳道边上且不在摊位内，并保留「途经点必须落在手绘路径上」检查。斜穿摊位或任意直角硬连返回 400「手动路径穿过摊位格内部」/「途经点必须落在可走泳道上，不能进入摊位格」。
- 补回归：`tests/test_m20_phase3.py` 用 300 个随机吸附途经点生成路径做摊位格相交检查（≥200 次有效样本、0 次穿格），并断言路径确实经过吸附点、绕行更长；`tests/m20_browser.js` 在 1440px / 375px 拖动后读取浏览器内已加载的官方摊位格，断言拖出的路径不穿格且经过途经点（取代原来的「必须正交」断言，因为路网接入段有正常的微小斜度）；另核对服务端规范路径逐段不与障碍相交。修复前审核方复现的 `x=70.4854` 竖线压 シ16～30、`y=48.05` 横线穿 カ/キ/ク 不再可生成，也不再可保存。

### R2 · 区块假名大面积漏标 → 按路口/区块边界切成过道段

- `blockLabelsForLanes` 改为**格子级邻接**（不再用区块外接矩形，否则横贯三馆的横向通道会把整列区块当成穿过它的障碍而漏标），`laneCuts` 按垂直泳道路口与区块边界把泳道切为过道段，`bestHit` 对每段按最大重叠/最小间距挑出两侧各一个相邻区块并标一次；同泳道内相同区块对去重，`start` / `end` 为过道段范围，地图 `.lane-block-label` 仍按段中点定位。横贯三馆的横向通道因此上下两侧都有标签；`h:65.35` 位于场馆边缘，只有上侧有相邻区块（符合实际）。
- 结果：e123 / e7 / w12 的每个 `hall:block` 都出现在至少一个过道标签里（审核方指出的 ウ、エ、コ、サ、ソ、ツ、ヌ、ネ、ヒ、フ、ヘ、ホ、マ、モ、ヤ 全部覆盖）；e123 每条长横向通道有 36 个过道段、36 个不同区块标签，`h:44.785` / `h:45.5` / `h:56.35` 等两侧都有标签；侧道同样标注。
- 补回归：`tests/test_m20_phase3.py` 断言三张底图 0 漏标、横向长通道标签数与两侧覆盖、段范围不越泳道、同泳道区块对不重复；`tests/m20_browser.js` 断言 `.block-kana-label` ≥100、横向泳道两侧都有标签、覆盖 ≥30 个区块。

### R3 · 手绘后里程与时间不变 → 按 pts 重算并推移后续到达

- `_apply_manual_paths` / `applyManualPaths` 按规范 `pts` 的加权长度（`scale_x` / `scale_y` + 路由器同样的 2 m 修正）重算本段 `leg_meters`，按出发时刻的 `_walk_speed_at` 重算 `leg_mins`，顺序推移本段及后续所有 `eta_min` / `eta_str` / `leave_min` / `leave_str`，按到达时刻用同一 `_queue_mins_at` / `queueMinsAt` 重算排队分档，并同步 `total_meters` / `total_walk_mins` / `total_queue_mins` / `total_mins` / `finish_clock`。Python 与离线 Provider 同构；清除手绘后路由器自动最短的值原样恢复。
- 虚构样例实测：第 1→2 站由 9 m / 0.5 min 绕行变为 **223 m / 4.1 min**，到达 10:41 → **10:45**，全天 346 → **560 m**、282 → **289 min**、结束 15:12 → **15:19**；「恢复本段最短」后逐项回到原值。
- 补回归：`tests/test_m20_phase3.py` 与 `tests/test_m20_phase3.js` 分别断言后端/离线 Provider 绕行后各项增加、恢复最短后逐项回到原值；`tests/m20_browser.js` 断言草稿条从 `+0 m` 变为 `+N m`、恢复最短后回到 `+0 m`；`tests/test_m20_phase3.js` 还断言离线规范 `pts` 与浏览器编辑器 `buildPath` 完全一致。

### 不阻塞建议（一并处理）

- 透明度滑块：打开规划设置时记录当时的值，点「取消」还原该值、`localStorage` 与地图（关闭 × 或保存则保留调整）；浏览器 1440px/375px 新增取消还原 + 刷新持久化断言。
- `strategy: "explore"` 兼容别名已从后端 `_draft` 去掉，三端策略集合统一 `smart` / `strict` / `shortest`；新增 `explore` 被拒断言。「探索优先」留到第 4 期。
- 入口 → 第 1 站不可手绘是有意为之，已写入 `requirements.md` / `design.md`：`manual_paths` 的 `pair` 只接受两个已选目标构成的有向相邻对，编辑地图跳过首段；入口/出口与馆间连接归 venue。
- `fix/hall-entrances` 已随 `942e994` 合入 main，本分支按要求 rebase 完毕；`static/index.html` 的 CSS 引用冲突已同时保留 `offline.css`、`hall_entrances.css`、`route_editor.css`。

### 复测结论

功能分支：不装 PyMuPDF 291 通过/9 跳过，装 PyMuPDF 291 通过/1 跳过；集成树 `354feb7`：300 通过/8 跳过；`node tests/m20_browser.js` 四项在功能分支与集成树均 OK；`node tests/test_js_router_parity.js` 一致；`check-branch` / `check-spec specs/m20-route-editor` / `check-privacy` 全 OK。`specs/m20-route-editor/testing.md` 已追加「第 3 期 R1～R3 修复实测」一节，`docs/api.md` 与 `docs/design/architecture.md` 同步。仍为 `spec_partial: true`（第 4 期未做）。

## Claude 审核 R1（2026-12-19）

结论：**CHANGES_REQUESTED**。弹窗布局、手机抽屉、选段/移动/删除/恢复最短、确认后重开保留、底图透明度均实测可用；但「拖出的路线吸附泳道」与「区块假名每条过道标一次」两项未达标，另有手绘后里程不变的问题。

### 已核对通过

- **范围门禁**：`51145e7..7d353b2` 共 25 个文件，代码全部落在 `scope: editor`（`backend/route_plan.py`、`static/core/route_editor*.js`、`manual_route_editor.js`、`route_plan.js`、`static/route_editor.css`）与共享目录；公共文件 `static/app.js` +5/-3、`static/index.html` +31，均低于 120 行；未触碰 venue 文件。功能分支不含 hall 实现。
- **测试**（审核方自建环境，源码取自 `7d353b2`，Python 3.12）：不装 PyMuPDF `Ran 264 tests`，跳过 8；装 PyMuPDF 2.3 `Ran 264 tests`，跳过 1；两次唯一报错为 `test_real_repo_specs_and_privacy_clean`，原因是审核用的导出目录不是 git 仓库，在 `7d353b2` 的 git 工作区内单独重跑该模块 12 项全部 OK。`check-privacy`、`check-spec specs/m20-route-editor` OK。
- **浏览器实测**（本机 Chrome 内核，虚构 8 站分布在東1/東2/東3，临时 SQLite）：
  - 1440px：全屏弹窗，左地图右侧栏；主页面无编辑面板；确认生效后弹窗关闭、地图放回原位。375px：地图在上，草稿信息为底部抽屉。
  - 从「改走法」列表选 1 → 2 段，地图上该段高亮、其余变淡；从选中段拖出途经点、拖动途经点移动、点「删除」、点「恢复本段最短」均生效；确认生效并刷新页面后手绘段仍在。
  - 图层顺序：底图 → 灰色隔断 → 着色摊位格 → 已选摊位半格 → 泳道分线 → 假名 → 动线 → 序号，动线与序号不被遮挡。
  - 规划设置的透明度滑块拖到 25% 后底图即时变淡并写入本机，刷新后保持。

### 必须修改

- **R1 自动补的拐弯不走泳道，路线会直接穿过摊位**（P3-AC2 / P3-AC3）。`manual_route_editor.js` 的 `buildPath` / `appendConnection` 只把途经点本身吸附到泳道，起点 → 途经点 → 终点之间用一个直角拐点硬连，拐点和连线都不检查泳道或摊位格。实测：
  1. 实际拖动途经点到中央大通道后，草稿路径出现 `x=70.4854` 从 `y=45.5` 到 `y=26.78` 的竖线，正好压在東1 シ16～シ30 的格子里；
  2. 点「添加途经点」生成的第一段是 `y=48.05` 从 `x=84.98` 到 `x=78.03` 的横线，横穿 カ15/46、キ15/46、ク15/46 三个区块；该结果可以确认生效，刷新后仍保存；
  3. 用同一函数、真实路网和摊位格做 300 次随机单途经点试验，吸附成功的 279 次里 276 次路线穿过摊位格内部。
  后端 `_manual_paths` 只校验直角和坐标范围，不校验是否在路网上，所以这类路径能被保存。
  **修改要求**：起点 → 各途经点 → 终点之间按 M13 路网求最短路拼接（与自动最短同一套路网），不要用直角硬连；后端与离线 `route_plan.js` 对 `pts` 增加「每段都落在路网边上 / 不进入摊位格内部」的校验，或由服务端根据 `waypoints` 重新生成 `pts`。补回归测试：随机途经点生成的路径不得与任何摊位格内部相交，并在 `m20_browser.js` 里断言拖动后的路径不穿格。
- **R2 区块假名大面积漏标，横向主通道只标一个区块**（P3-AC4）。`blockLabelsForLanes` 把整条合并后的泳道当成一条过道，每侧只取最近的一个区块。実测東1・2・3：39 个区块里有 15 个从未被标出（ウ、エ、コ、サ、ソ、ツ、ヌ、ネ、ヒ、フ、ヘ、ホ、マ、モ、ヤ），43 条泳道里 15 条没有标签；横贯三馆的 `h:44.785`、`h:45.5`、`h:56.35`、`h:65.35` 四条横向通道都只标了一个「シ」，另一侧为空。jing 的要求是「每条过道只标一次、侧道也标、标出左右两侧区块」。
  **修改要求**：按路口把泳道切成过道段（或按两侧区块边界切分），每段两侧各标一次相邻区块；补测试：e123 / e7 / w12 每个区块至少出现在一个过道标签里，横向通道两侧都有标签且与实际相邻区块一致。
- **R3 手绘绕行后步行距离和时间不变**。拖出明显更长的绕行后，草稿条仍显示 `+0 m`、`12:03 → 12:03`，1 → 2 段仍是 91 m，全天仍为 978 m；`_apply_manual_paths` 只替换 `corridor_pts`，没有重算本段里程与到达时间，用户无法比较绕行代价。
  **修改要求**：手绘段按 `pts` 长度（与路由器同一比例尺）重算本段步行距离、时间和后续到达时间，后端与离线 Provider 同构；补测试断言绕行后里程增加、恢复最短后回到原值。

### 建议（不阻塞）

- 底图透明度滑块拖动即保存，点规划设置的「取消」不会还原，和同一弹窗里其它设置的行为不一致，可以在取消时恢复打开前的值。
- 后端仍接受 `strategy: "explore"` 并当作 `smart` 处理，而本期已去掉「探索优先」按钮，建议去掉该兼容或在规格里写明。
- 入口 → 第 1 站这一段不能手绘（编辑地图跳过首段），如是有意为之请在规格里写明。
- `fix/hall-entrances` 若先合入 `main`，本分支需 rebase 一次，冲突预计只在 `static/index.html` 的样式引用处。

## Claude 审核 R2（2026-12-19）

结论：**CHANGES_REQUESTED**。R1～R3 都已修好并实测通过；新发现一个阻塞问题 R4：删除手绘路段两端的摊位后，当天动线整天读不出来，也无法进入编辑修复。

### 已核对通过

- **基线与范围**：`571c93a` 以最新 `origin/main`（`942e994`，已含 hall 修复）为祖先；相对 main 的代码只落在 editor 范围与共享目录，公共文件 `static/app.js` +5/-3、`static/index.html` +31。
- **测试**（源码取自 `571c93a`，Python 3.12）：不装 PyMuPDF `Ran 291`，跳过 9；装 PyMuPDF 2.3 `Ran 291`，跳过 1。两次唯一报错仍是导出目录不是 git 仓库导致的 `test_real_repo_specs_and_privacy_clean`，在 `571c93a` 的 git 工作区内重跑 `tests.test_agent_guard` OK；`check-privacy`、`check-spec specs/m20-route-editor` OK。
- **R1 已修复**：浏览器里把 1 → 2 段拖到中央大通道上 R1 曾出问题的同一位置（70.49, 45.5），生成路径为 `85.1 竖向 → 45.5 横向 → 69.7 / 68.82 竖向`，逐段与摊位格比对无一相交；页面内对当前 7 段真实路线各取 30 个随机途经点（共 210 次）全部生成成功，与摊位格内部零相交。服务端会按途经点重新生成路径，不再信任客户端传来的折线。
- **R2 已修复**：東1・2・3 共 37 个有格子的区块全部至少出现一次，横贯三馆的上沿通道两侧各区块逐一标出；没有出现同一过道段重复标同一区块。
- **R3 已修复**：同一次拖动后草稿条显示 `+12 m`，1 → 2 段 91 m → 103 m，全天 1073 m → 1085 m；确认后刷新仍保持。
- 建议项：透明度「取消」还原、去掉 `explore` 别名、入口 → 第 1 站边界写入规格，均已处理。

### 必须修改

- **R4 删除手绘路段端点的摊位后，当天动线整天读不出来，且无法进入编辑修复**。`_read`（`backend/route_plan.py`）和离线 `static/core/route_plan.js` 第 357 行对已保存的 `manual_paths` 直接调用严格校验，任何一段不再是「当前顺序中的相邻两站」就抛错；而 `db.delete_user_booth` / `_update_route_membership` 只从 `ordered_ids` 移除摊位，不清理 `manual_paths`（锁定段有 `_protect_route` 保护，手绘段没有）。复现：
  1. 后端脚本：确认一条 1 → 2 手绘段后调用 `db.delete_user_booth(uid, 第 2 站)`，随后 `read_route` 抛 `ValueError: 手动路径必须对应当前顺序中的有向相邻站点`；
  2. 浏览器：确认手绘段后在清单里打开第 2 站点「删除此摊位」，刷新后 `GET /api/route?day=1` 返回 400，地图上整天动线消失，点「编辑动线」只提示「请等待当天动线加载完成」，用户无法自救。
  同样的问题也会出现在把端点摊位改到别的日期、改成不去（NONE），以及以后路网更新让某段重新生成失败的情况。
  **修改要求**：读取已保存方案时不要因手绘段失效而整体失败，应像 `invalid_locks` 一样丢弃或标记失效段（该段回到自动最短，并给出提示），后端与离线一致；删除摊位、改日期、改成 NONE 时同步清掉涉及该摊位的 `manual_paths`。补回归测试：确认手绘段后删除端点 / 移日 / 设为 NONE，当天动线仍能读取、导出与进入编辑；路网版本变化导致重新生成失败时同样不抛错。

### 建议（不阻塞）

- 手绘段的端点摊位变动时，可以参照锁定段给一句提示（例如「第 N 段手绘路线已失效，已恢复为最短」），方便用户知道发生了什么。

## Antigravity 修复回复（R4）

- **读取容错**：后端 `_read` 与离线 `read` 对已保存 `manual_paths` 使用逐段容错校验；失效段被丢弃，恢复该段自动最短路，并返回 `edit.invalid_manual_paths` 与 `invalid_manual_path` 警告。显式提交的草稿仍保持严格校验，避免把错误路径写回方案。
- **成员变更清理**：`backend/db.py` 新增 `_prune_route_paths`，删除摊位、改日期、设为 `NONE` 以及批量移出路线时，删除所有涉及该摊位的 `manual_paths` 并更新方案 revision；离线 `route_plan.js` 在既有 membership/protect 链路中同步修剪保存的手绘段。未改 `data_provider.js`。
- **回归测试**：补充后端与离线的删除端点、移日、设为 `NONE`（含批量）及已存方案重新生成失败场景；断言当天读取、导出、预览和编辑入口均可用。浏览器新增确认手绘→删除端点→刷新→GET 200→重新进入编辑的链路；同时修正测试中弹窗遮挡站点选择器的自身误报。
- **复测**：集成树全量 Python 测试通过；`tests/m20_browser.js` 的 `1440px HTTP + SQLite`、`375px Capacitor bridge + SQLite`、`1440px phase3 modal/lanes/waypoint/opacity`、`375px phase3 modal/lanes/waypoint/opacity` 全部通过；`node tests/test_js_router_parity.js`、JS/Python 语法检查及 `check-branch`、`check-spec`、`check-privacy` 通过。

**R4 结论：** 已按要求修复，等待 Claude 第 3 轮复核。`supervisor_signoff` 保持 `PENDING`，未推送 `main`。

### 主管 override 合入 · 2026-12-19 18:15（看板按钮）
jing 于 2026-12-19 18:15 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `FIXED_READY_FOR_REVERIFY`（第 3 轮），由 jing 本人审核后合入 `reviewed_commit` 9bfd9b5。上面的状态与终止标记由合并脚本按 jing 的 override 写入，其余门禁（只合审过版本、防夹带、范围/文档门禁、隐私与全量测试）照常执行。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
