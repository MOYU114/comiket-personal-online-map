---
phase: phase-m22
specs:
  - specs/m22-list-merge-order
branch: feat/list-merge-order
integration_branch: test/integration
scope: editor
scope_exempt: scripts/sync_mobile_assets.py # 离线打包需把 /route_editor.css 改写成相对路径，见下方说明
reviewed_commit: 95757ea99c8d654e100c42653668e72dbe165ccc
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T20:45:47+08:00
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

---

## Claude 审核（第 1 轮）· CHANGES_REQUESTED

- 审核对象：`fa834f2`（特性分支 `feat/list-merge-order`），集成树 `ef65971` 同步抽查。
- CI：`fa834f2` 的 GitHub Actions「CI & Multi-Platform Gate」`verify` 为 success（run 50466767614）；基于最新 `origin/main`（942e994）。本地不重跑全量。
- 实机：用 `tests/m22_browser.js` 同一夹具（1 日目 6 站 + 2 日目 2 站），在特性分支和集成树各开一次 1440×960 与 375×812，切换「地图 / 动线 / 清单」三个标签并量尺寸。

### 逻辑部分（通过）

`destinations()` 只给出 `route_groups.move` 能落到的位置，锁链、已买、选区边界都走 `splitGroups`，没有绕过；地图弹窗 `#popMoveTo`、行内下拉、数字输入三处共用 `destinations()/resolvePosition()/apply()`，最后都进 `routeEditor.move()` 的 M20 草稿，确认前 `ui.route` 不变；跨天行不给顺序控件。这部分不用返工。

### 需要修改

**R1（排名信息冗余，必须改）**：每个站点行的「顺序」格里同时放了 5 样东西：`#N` 徽标、值为 N 的数字框、「第 N 位（当前）」下拉、拖拽把手 `⋮⋮`、↑↓ 两个按钮，“第几位”在同一格里重复了三次；表头上方还有「按访问顺序排列（即优先级顺序）」一行，左侧动线区又加了 `.itinerary-hint` 解释同一件事。另外优先级格里「不去」按钮和「去」勾选框是同一个开关的两种写法，完整模式「信息」列的优先级小标签又重复了一次 S/A/B/C。
改法：顺序格只留一个控件，即一个显示 N、可直接改数字的输入框（样式做成徽标，失焦或回车生效），左边一个拖拽把手；去掉独立的 `.step-num` 徽标和行内 `.order-move-select`（“移到第 N 位”的下拉只保留在地图弹窗里，仍调用同一个 `destinations()`）；↑↓ 只在手机上保留，且和输入框放在同一行。删掉「去」勾选框（「不去」按钮已经表达），删掉「信息」列里的优先级小标签，表头上方的说明行和 `.itinerary-hint` 合成一句。

**R2（表格缩放，必须改）**：
- 1440px：右侧清单面板宽 579px，但 `.merged-list-table` 的 `min-width: 780px`（完整模式实测 924px），紧凑模式就要横向滚动；「已买」列在 x=1360–1424，被面板右边（1421）切掉一截，「备注」「动线」两列整列在可视区外。每行高 115px，一屏只能看到约 5 行。
- 375px：表格 `min-width: 690px` 放在 353px 宽的容器里，「已买」勾选框在 x≈463，必须先横向滚动才能打勾，而现场最常用的动作就是打勾；每行高 143px，「动线」标签里清单被 `max-height: 340px` 限高，整页滚动里再套一个滚动区，一屏只能看到 2～3 行。
- 改法：紧凑模式在 1440px 下不允许横向滚动（表格宽度 ≤ 面板宽度），行高目标 ≤ 56px；可以把「画师 / 展位 / 日期」合成一格两行显示。375px 改为每站两行的卡片式行：第一行「顺序输入框 + 画师 + 已买勾选」，第二行「展位 + 优先级下拉」，主要操作不需要横向滚动；次要列只在「完整」模式出现，可以横向滚动。去掉「动线」标签里清单的 `max-height` 内层滚动。
- 测试：在 `tests/m22_browser.js` 里加断言，1440px 和 375px 紧凑模式下 `#listContainer` 的 `scrollWidth <= clientWidth`，且每行 `.chk-bought` 都在视口横向范围内。

**R3（地图为空 / 效果图证据有误，必须改）**：我在特性分支和集成树、1440px 和 375px、「地图 → 清单 → 地图」来回切换下都没有复现空地图：`#mapSvg` 正常显示东 1～3 馆格子，6 个站点编号和路线都在。但提交的 `specs/m22-list-merge-order/design/merged-list-1440.png` 里地图只有设施图标、没有馆内格子，说明截图时地图还没画完，或者某个加载顺序下地图确实会空。改法：截图前等地图画完（等 `#mapSvg` 里摊位格出现、`booth_cells` 加载完成），重新截 6 张图；在 `m22_browser.js` 里加断言“合并表渲染后地图里有摊位格和 N 个站点标记”，防止以后真的出现空地图。如果开发方能复现空地图，需要说明原因并修复，不能只换图。

**R4（小问题，建议一起改）**：
- 数字输入了一个不可达的位次（例如被锁段挡住）时只弹提示，输入框里仍然留着错误数字，没有恢复成当前位次；失焦时还会再触发一次 `change`，提示弹两次。失败后应把值恢复成当前位次。
- `ord` 取 `step.order`，而下拉的“当前”取 `index + 1`，两者不一致时会显示两个不同的位次；R1 改完后统一用 `index + 1`。
- 每行渲染都对每个分块调用一次 `route_groups.move`，整表是 O(n³)；站点多时（例如 80 站以上）可以改成只在打开下拉或输入时才算可达位置。

### 复审要求

R1～R3 改完后把状态改成 `FIXED_READY_FOR_REVERIFY`，`reviewed_commit` 更新为特性分支最新提交，附上重新截的 1440px / 375px 图（紧凑模式整表无横向滚动、地图有内容）。

### 2026-12-19 · WorkBuddy 补充核查（第 1 轮，CHANGES_REQUESTED）

正式基线 `fa834f2b829fb36c60287356f278df9d6a041b41`，集成快照 `ff4155c`。下述结果针对本地 `809f5fc1c0145af1d0ccf965b5b364017a5b6172` 加未提交的两份浏览器脚本和五张图。核查者曾参与本地修复提交，本记录不替代独立签发。命令从 M22 特性工作树执行。

- **R1 已修复（本地）**：`static/core/route_editor_list.js` 的 `orderCell`、`row`、`renderItinerary` 已去重，弹窗保留下拉，手机用上下按钮。列表与编辑器在 create 时委托，未见 render 重复注册。复现 R1～R4：`NODE_PATH=/private/tmp/pw/node_modules node tests/m22_browser.js`，1440 HTTP 与 375 Capacitor SQLite 两场景通过。
- **R2 核心布局已修复，首屏证据不足**：`tests/m22_browser.js::assertCompactFits` 两端宽度、全部 `.chk-bought` 横向边界、桌面行高 ≤56、手机两行及无内层纵滚断言通过。完整模式允许横滚。补充在自动滚动前测首个勾选框的可见纵坐标和可点击性；当前 capture 会滚动。
- **R3 部分修复，阻塞**：`static/app.js:1388` 的 `renderMap` 把 `probe.onerror` 和 `onload` 都接到 `mapReady`，旧回调也能写当前 SVG。`tests/m22_browser.js:78` 的 `waitMap` 已检查格表、格子和站点，但不能证明底图成功。复现：用上述夹具，在 goto 前加 `await page.route("**/maps/e123.svg", r => r.abort())`，检查 `#mapSvg.dataset.mapReady` 和加载提示；失败不得置 1。请区分失败与成功、忽略过期回调，补地图→清单→地图后格子、6 个徽标及 `.route-seg-group` 路线断言。六张图相对旧基线均变更，五张仍未提交，未逐图确认最终画面。
- **R4 部分修复，阻塞**：越界、锁段恢复与单次提示通过，`destinations` 已按需计算。`static/app.js:1893` 的 `.pop-eta-badge` 和 `renderMap` 的 `orderMap` 仍读 `step.order`，`route_editor_list.js::render` 用 `index+1`。复现：在上述六站夹具中给第 5 站设置 `order=99`，执行 `renderAll()`，点该站徽标，比对 `.order-num-input`、`.pop-eta-badge`、`#popMoveTo` 当前位置；应都为 5。请统一按可见 steps 的索引显示并补错位夹具。
- **R5 兼容性证据不足**：`NODE_PATH=/private/tmp/pw/node_modules node tests/m20_browser.js` 失败 1 次，`:225` 对隐藏 `#entrySelect` 调用 selectOption 超时。未认定是 M22 引入；请在含本次 M22 修复的集成快照验证全屏编辑、选站、锁段、拖拽、确认。仅要求 M22 兼容性证据。
- **R6 提审阻塞**：`git merge-base --is-ancestor 809f5fc origin/test/integration` 返回 1。`git diff --numstat origin/main...HEAD` 公共文件 app.js/index.html/mobile.js 分别 48/6/3 行；editor 范围及离线打包单行豁免有说明。四件套齐，`design.md` §4 仍列旧控件，`testing.md` 仍为旧记录。请同步文档、提交最终脚本与截图、按最新 main 校验并完成双环境及集成回归，在原单填特性分支最终 SHA（非合并提交）后申请复核。

其他实测：`python3 -B -m unittest discover -s tests -p 'test_m22_list_merge_order.py' -q` 5 通过（含跨天、已买、选区和锁链），同命令换 `test_fix_search_autofill.py` 3 通过，合计 0 失败 0 跳过。`node --check` 检查 static/app.js、static/mobile.js、static/core/route_editor_list.js、static/core/route_editor_ui.js、tests/m22_browser.js、tests/m20_browser.js 共 6 通过；`python3 -B scripts/agent_guard.py` 分别执行 `check-branch`、`check-spec specs/m22-list-merge-order`、`check-privacy` 均通过。

## 实现方回复 · 第 1 轮及补充核查（原基线 fa834f2）

- R1 删除冗余控件，清单徽标输入、弹窗下拉共用按需目的地计算；手机保留上下移。
- R2 桌面行高 45px，两端宽度 579/579、353/353，首个已买框在自动滚动前中心命中。手机清单前置。
- R3 原探针错误也置成功，改用实际底图 load/error 并忽略旧节点；断网失败、地图清单往返、切馆返回格子、六徽标和路线通过，重截六图。
- R4 可见站序 index+1，99 错位、不可达恢复、失焦去重通过。另修复弹窗错误传递移动目标。
- R5 特性及集成均跑 tests/m20_browser.js、tests/m22_browser.js（1440 Web、375 Capacitor SQLite 桥接）。集成侧含 M20 P3，侧栏挂载同一清单、退出还原，使用集成入口 E1a/E1b，验证全屏、选站、锁段、拖拽与确认。同步 main 2c0cebc 后特性分支也已包含 P3 适配及双端全屏回归。
- R6 规格与实测已同步。特性 run-tests 双环境通过，集成 run-tests --no-record 双环境通过。请求独立复核。

---

## Claude 复审（第 2 轮）· APPROVED_TERMINATE

按 jing 的要求，这一轮只看代码逻辑，测试和实机检查以 WorkBuddy / Astra 的记录为准。
- 审核对象：`95757ea`（特性分支最新提交，基于 `origin/main` 2c0cebc）。`origin/main..95757ea` 里只有 M22 自己的提交和两次同步 main 的合并，没有带进 `test/integration` 的合并提交。GitHub Actions「CI & Multi-Platform Gate」对 `95757ea` 是 success。
- 公共文件：`app.js` +44/−20，`index.html` +3/−2，`mobile.js` +2/−1，都在 120 行以内。

逐条核对：
- **R1 已修复**：顺序格只剩拖拽把手、一个数字输入框、↑↓（CSS 只在手机显示）；`.step-num` 徽标、行内下拉、「去」勾选框、「信息」列优先级小标签和 `.itinerary-hint` 都删了。“移到第 N 位”下拉只留在地图弹窗，和输入框共用 `destinations()/resolvePosition()`。
- **R2 已修复（代码层面）**：画师 / 展位 / 日期合成 `.col-who` 一格；紧凑模式不再输出次要列（6 列，完整模式 9 列，`colspan` 与列数一致）。尺寸断言由实现方和 WorkBuddy 的浏览器回归负责。
- **R3 已修复**：`renderMap` 只在底图 `<image>` 的 `load` 时把 `mapReady` 置 `1`，`error` 时置 `error` 并显示失败提示；`svg.contains(base)` 会把重绘后过期节点的回调丢掉。
- **R4 已修复**：地图徽标、悬停提示、弹窗 `#N`、清单输入框都改用可见 steps 的 `index + 1`。输入不可达的位次会提示并把输入框恢复成当前位次；值没变时直接返回，`committing` 挡住重绘时的重复 `change`。可达位置只在打开弹窗或提交输入时才计算，不再每次渲染整表都算一遍。另外顺带修好了一个第 1 轮漏看的真 bug：弹窗「移到第 N 位」原来把 `from` 当成目标传给 `moveTo`，现在是 `(_, to) => moveTo(to, false)`。
- **R5**：M20 第 3 期全屏编辑打开时，把整个清单面板移进侧栏，关闭时放回原位；`#listContainer` 上的选站 / 锁段委托跟着节点一起移动，不会丢。草稿仍只走 `routeEditor.move()` → M20 `preview`。
- **R6**：`reviewed_commit` 是特性分支提交，规格四件套齐全。

遗留（不阻塞合入）：
- 输入框在已锁定或被选区挡住的站上仍然可以输入，由 `resolvePosition` 弹提示并恢复数字。建议以后在不可移动的站上直接把输入框置灰，少一次无效操作。
- `setShowCellGrid` 现在每次开关都整张地图重绘，站点很多时可以改成只重画格子层。

结论：可以合入 `main`，等 jing 在看板上终审。

#### 合入说明（给 jing）
- **改了什么**：右侧两张清单合并成一张表（顺序、画师、展位、日期、优先级、已买、备注，次要列可折叠）；顺序列可以直接填数字或选“移到第 N 位”插队，其余自动顺延；地图弹窗的“移到第 N 位”和表格用同一套逻辑。已有确认动线时，改顺序先进草稿，确认后才生效。
- **为什么**：原来两张表信息重复、改顺序要来回找；jing 要能直接插队。
- **影响范围**：清单界面、地图弹窗排序选项、手机 375px 布局和安卓离线包（打包脚本多改写一个 CSS 路径）。不动数据库和接口。
- **风险**：低。已买站和锁链仍受 M20 规则保护，不能被插队绕过。
- **测试**：实现方全量与浏览器流程测试通过；合入时看板脚本再跑一次全量。
- **合入后要做**：部署后在手机上看一眼合并表能否横向滚动。

### 合入备注（Claude，2026-12-19）
只补上面的合入说明，审过版本 `reviewed_commit` 不变（95757ea）。

### 主管终审 · 2026-12-19 20:45（看板按钮）
jing 于 2026-12-19 20:45 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
