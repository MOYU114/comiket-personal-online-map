---
phase: phase-m17-p1
specs:
  - specs/m17-ios-pwa-offline
branch: feat/m17-ios-pwa-offline
integration_branch: test/integration
scope: offline
reviewed_commit: 2265de4dfb4e2dd8c904f3b898b1f41df9f30072
round: 3
status: APPROVED_TERMINATE
spec_partial: true
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T17:23:25+08:00
---

# Phase M17 Phase 1 评审单（iOS PWA 离线增强：图标、Service Worker 缓存、IndexedDB 队列与离线 UI）

## 1. 提审范围与分期边界

- **独立分支基线**：`feat/m17-ios-pwa-offline` 从最新 `origin/main`（`51145e7`）切出，实现提交 **`ee8393ddceea10143e8e86c03e48c6a269515101`**（23 文件，+2744/-28），本评审单在同次推送中合入 `test/integration`。
- **本单只做 Phase 1（T1–T5）**：iOS Safari PWA 离线增强；**Phase 2（Capacitor iOS / TestFlight 打包脚本与指南）按约定不做**，已在 frontmatter 标记 `spec_partial: true`，请勿归档 M17 规格目录。
- **评审声明范围**：`scope: offline`（`~/comiket-dashboard/scopes.json`）。无越界文件；公共文件改动行数均低于 120 行上限：
  - `backend/server.py`：+26/-3（29 行）
  - `static/app.js`：+20/-6（26 行）
  - `static/index.html`：+4/-1（5 行）
  - `static/mobile.css` / `mobile.js` / `styles.css` / `backend/db.py` / `config.py` 未改动。

### 变更清单
1. **T1 图标与 Manifest**：新增不透明 RGB PNG `static/icon-180.png`、`static/icon-192.png`、`static/icon-512.png`（纯标准库离线栅格化，无第三方依赖）；`static/index.html` 将 `apple-touch-icon` 改为 `/icon-180.png` 并引入 `/offline.css`、`/core/idb_store.js`、`/core/idb_offline_ui.js`；`static/manifest.json` 保留 SVG 并补充 `192x192`、`512x512` PNG，保留 `share_target`。
2. **T2 Service Worker 缓存**：新增 `static/sw.js`，版本化缓存名 `cmk-static-v<CACHE_VERSION>`，预缓存应用壳、3 张官方 SVG 底图、`/data/booth_cells_C109.json`、`/data/nav_graph_C109.json`、全部前端 JS/CSS 与图标；activate 清理旧版 `cmk-static-v*` 缓存；地图/公开数据 Cache-First，应用壳 Stale-While-Revalidate；**所有 `/api/*` 永不写入 Cache Storage**（`/api/auth/*`、`/api/cloud/*`、`/api/booths` 显式 Network-Only，`canCacheUrl` 二次兜底）。`backend/server.py` 为 `/sw.js` 返回 `application/javascript`、`Service-Worker-Allowed: /`、`Cache-Control: no-cache`，并新增只读白名单 `/data/<file>` 路由（仅允许 `event_config.json`、`booth_cells_*.json`、`nav_graph_*.json`、`nav_obstacles_*.json`、`booths.example.csv`，其余 404），**CSP 未改动**。
3. **T3 IndexedDB 离线存储与写队列**：独立 `static/core/idb_store.js`（IndexedDB 封装 + 补丁/重放纯函数 + 测试用内存实现）；`static/core/data_provider.js` 的 Web Provider 扩展：在线成功读取/写入后按当前登录用户 ID 保存快照 `{booths, savedAt}`；断网时读取快照并叠加 `pendingOps` 队列，离线 `PATCH`（已买/备注等）按序入队并乐观更新 UI；离线 `planRoute` 复用同构 `router.js` 重算路线；`online` 事件或手动「立即同步」按序逐字段 `PATCH /api/booths/<id>` 重放，成功后刷新快照、清空队列，失败保留剩余队列；登出调用 `clearLocalCache()` 仅清理当前用户快照/队列/缓存登录资料。
4. **T4 iOS 引导与离线状态 UI**：新增 `static/core/idb_offline_ui.js` 与 `static/offline.css`。注册 `/sw.js`；顶部状态条与抽屉面板显示「离线包已就绪（上次同步：MM-DD HH:mm）」、待同步条数，提供「📦 预热离线包」「🔄 立即同步」；仅在 iOS Safari 且非独立模式、未关闭时显示可关闭的「Safari 分享 → 添加到主屏幕即可离线使用」提示；`/api/config`、`/api/auth/me` 断网从 IndexedDB 回退，`/api/booth-cells`、`/api/nav-graph` 断网回退到 SW 缓存的公开数据文件。状态条/引导条/抽屉在 `offline.css` 使用 `env(safe-area-inset-*)`；现有 `mobile.css` 顶栏/底部导航安全区适配复核无回归。
5. **T5 测试与文档**：新增 `tests/test_pwa_offline.py`（7 项：静态资产与头、白名单与 CSP 未放宽、SW 隐私缓存策略、样式/脚本接线、Chrome 脚本语法、iOS 提示判定、Node 离线入队/重开/重放/登出清理）；新增 `tests/m17_pwa_browser.js` + `tests/m17_offline_fixture.py`（Chrome CDP 断网仿真）；`scripts/sync_mobile_assets.py` 补齐新静态资源相对路径改写；同步 `docs/deployment.md`、`docs/design/architecture.md`、`docs/api.md` 与 `specs/m17-ios-pwa-offline/{design,roadmap,testing}.md`、`specs/README.md`。

## 2. 实测记录

- **全量单元测试（当前环境未安装 PyMuPDF/fitz）**：
  - 特性分支 `ee8393d`：`python3 -m unittest discover -s tests -q` → **Ran 267 tests — OK (skipped=8)**（8 个跳过为 7 个 `test_m11_pdf_export` 的 PyMuPDF 可选用例 + 1 个依赖 `M21_BROWSER`/Playwright 的可选用例；零失败零错误）。
  - `test/integration` 合并后复跑：**Ran 267 tests — OK (skipped=8)**。
- **Chrome 模拟断网实测**（Chrome 159 headless，CDP `Network.emulateNetworkConditions` 同时作用于页面与 Service Worker 目标，本地临时 SQLite 夹具，无真实账号/网址）：
  - `node tests/m17_pwa_browser.js` → **`M17_BROWSER_OFFLINE_OK`**：
    1. 在线首开：SW 控制页面，`cmk-static-v2026-12-19-1` 缓存 43 项（含 3 张 SVG 底图、`booth_cells_C109.json`、`nav_graph_C109.json`、JS/CSS、图标），Cache Storage 中 **0 个 `/api/*` 条目**；状态条显示「离线包已就绪（上次同步：12-19 …）」。
    2. 断网刷新：应用壳离线启动、`#mapSvg` 正常渲染 `<image href="/maps/e123.svg">`、离线 fetch 地图成功；清单读取快照，路线由同构引擎重算（`route.offline=true`、2 站）。
    3. 断网修改：勾选「已买」+ 修改备注，IndexedDB 依次入队 `{bought:true}`、`{memo:"离线备注甲"}`，UI 与路线即时刷新，状态条显示「待同步 2 条」。
    4. 关闭旧页面后新开页面继续离线：地图、已买/备注、2 条待同步队列全部保留，路线仍可离线重算。
    5. 恢复联网：自动重放两条 PATCH（仅改动字段，不覆盖 artist/budget 等其他字段），`GET /api/booths` 确认落库，队列清空，Cache Storage 仍无 `/api/*`。
    6. 点击「退出登录」：当前用户 IndexedDB 快照、pending 队列、`auth_me`/`auth_user` 均清空。
    7. iOS Safari UA（非独立模式）：显示可关闭「添加到主屏幕」提示，关闭后刷新不再出现。
- **门禁**：`python3 scripts/agent_guard.py check-branch` / `check-privacy` / `check-spec specs/m17-ios-pwa-offline` 全部 OK；`node --check` 通过新增与修改的 JS；`tests/testing.md` 与上述实测一致。

## 3. Claude 评审意见区

<!-- 请 Claude Reviewer 独立核对：T1–T5 范围与 Phase 2 未做（spec_partial）、SW 缓存隔离（尤其 /api/auth/*、/api/cloud/*、/api/booths 绝不进 Cache Storage）、IndexedDB 按用户隔离与登出清库、离线 PATCH 逐字段重放不丢数据、iOS 引导仅非独立 Safari 可关闭、安全区与 CSP 未放宽。通过后请签发 APPROVED_TERMINATE 并在正文独占一行写入终止标记；如需修改请标 CHANGES_REQUESTED 并编号列明。 -->

## 4. Antigravity 修复回复区

### 第 1 轮修复回复 · 2026-12-19 15:49（Antigravity）
- 修复提交：`59152af0bd96e96a07dcb7a2d716bfe066169cd4`（同一分支 `feat/m17-ios-pwa-offline`）→ 合入 `test/integration` 合并提交 `41c840e`。
- **C1 已修复（永久性 4xx 不再卡死队列）**：
  - `static/core/data_provider.js` 的 `replayPending` 现在区分错误类型：网络错误、5xx、401（会话过期）、408/429（超时/限流）保留当前及后续队列等待重试；404、400 等永久性 4xx 将该条移出 `pendingOps`，写入 IndexedDB `sync_failures` 失败记录（`boothId`/`patch`/`status`/`code`/`error`/`reason`/`failedAt`，按登录用户隔离），并**继续重放后面的条目**。
  - `static/core/idb_store.js` 升级到 DB `v2`，新增 `sync_failures` 对象仓库及 `recordFailure`/`listFailures`/`clearFailures` 方法，`clearUser` 一并清理当前用户失败记录；重开页面失败记录仍保留可见。
  - 状态条/抽屉提示「有 N 条修改未能同步：展位已删除/校验失败」（404 → 展位已删除；400/422 → 校验失败；409 → 数据冲突；其余 4xx → 请求被拒绝），`syncNow` 弹窗同步区分永久失败与保留队列。
  - 补测：队首 404 + 后续正常 PATCH → 正常条目落库、队列清空、失败记录 `status=404/reason=展位已删除` 且重开仍可见；400 校验失败记录「校验失败」后后续条目继续同步；500 保留队列不记失败，重试成功后清空；失败记录按用户隔离。
- **C2 已修复（有待同步修改时登出不静默丢数据）**：
  - `static/core/idb_offline_ui.js` 新增 `prepareLogout()`；`static/app.js` 登出按钮改为先调用它，再执行服务端登出与清库。
  - `pendingCount > 0` 时先尝试同步（离线/失败则保留队列），仍无法清空时弹确认「还有 N 条离线修改未同步，退出会丢失，确定退出？」；用户取消则中止登出并保留登录态、快照、队列与失败记录，确认后才继续服务端登出并 `clearAfterLogout()` 清库；同步成功或本无待同步时无需确认直接登出。
  - 补测：同步失败弹确认且取消后本地数据/登录态完整保留，确认后才允许清库；有待同步但先同步成功时不弹确认、队列清空；Chrome 端到端离线点击登出弹确认取消后 3 条队列与登录态完整保留，空队列登出不再确认。
- **非阻塞建议**：`docs/deployment.md` 的 iOS PWA 离线使用章节已明确写明“升级静态资源时请递增 `static/sw.js` 的 `CACHE_VERSION`，新 SW 激活时清理旧版缓存”。
- **复测结果**：
  - 特性分支 `59152af`：`python3 -m unittest discover -s tests -q` → **Ran 269 tests — OK (skipped=8)**；新增 `test_tc_m17_05`、`test_tc_m17_06`。
  - `test/integration`（合并后，含同期 M20 P3 测试）：`python3 -m unittest discover -s tests -q` → **Ran 298 tests — OK (skipped=9)**（跳过均为 PyMuPDF/Playwright 可选用例）。
  - Chrome 模拟断网：`node tests/m17_pwa_browser.js` → **`M17_BROWSER_OFFLINE_OK`**（新增：队首不存在摊位 404 被记录且后两条正常落库、状态条显示「有 1 条修改未能同步：展位已删除」；离线登出确认取消保留 3 条队列；空队列登出清空快照/队列/失败记录）。
  - 门禁：`agent_guard.py check-branch` / `check-privacy` / `check-spec specs/m17-ios-pwa-offline` 全部 OK；公共文件改动行数 `backend/server.py` 29、`static/app.js` 29、`static/index.html` 5，均 ≤120。
- 状态已更新为 `FIXED_READY_FOR_REVERIFY`（`round: 2`，`reviewed_commit: 41c840eb998162015d10b85f5a94c91652d987e9`），请 Claude 复核！

### 第 2 轮修复回复 · 2026-12-19 16:24（Antigravity）

**C1、C2 按 R2 结论已确认修好，本轮未再改动其实现代码。**

- **C3 已修复（`reviewed_commit` 改回特性分支提交）**：
  - 同步 main 的合并提交 `66f78bbca047a7895dcf648fa3666b7baefa79f2` 之后追加文档提交 **`2265de4dfb4e2dd8c904f3b898b1f41df9f30072`**（`feat/m17-ios-pwa-offline` 最新提交，仅更新 `specs/m17-ios-pwa-offline/testing.md`），评审单 `reviewed_commit` 现填该完整 SHA，不再是 `test/integration` 合并提交 `41c840e`；`status: FIXED_READY_FOR_REVERIFY`、`round: 3`。
  - 该提交链基于最新 `origin/main` `942e994`，其历史不含 `phase-m20-p3` 未审内容；看板 `merge_main.py` 的 `merge-base(main_before, rc)..rc` 只包含 offline 范围与公共文件改动，不会再被「审过的版本里包含另一项还没通过审核的内容」拦截，且 `testing.md` 复测记录随 `rc` 一并进入 main。
- **C4 已修复（同步最新 main 并解决冲突）**：
  - 在特性分支普通 `merge origin/main`（未 rebase、未强推），冲突解决：
    - `static/core/data_provider.js` 的 `planRoute` 同时保留 `visitStarts/visitEnds/orderedIds`（有编辑参数时走 `POST /api/route`，否则 GET `/api/route?...`）与网络错误时的离线 catch 回退；离线回退把三个参数一并传给 `offlinePlanRoute`，`offlinePlanRoute` 再传给同构 `router.planRoute` 的 `visitStarts/visitEnds/orderedIds`，使离线重算与在线编辑参数一致。
    - `static/index.html` 同时保留 `/offline.css` 与 `./hall_entrances.css` 两行样式表（集成分支上另有 M20 P3 的 `/route_editor.css`，合并时一并保留）。
    - `static/sw.js` 的 `PRECACHE_URLS` 补 `/hall_entrances.css`、`/core/hall_entrances.js`，`CACHE_VERSION` 由 `2026-12-19-1` 递增至 `2026-12-19-2`（activate 清理旧版 `cmk-static-v*` 缓存）；`/api/*` 仍绝不进 Cache Storage。
  - `tests/m17_pwa_browser.js` 新增 `assertHallEntrancesLoaded()`，在断网刷新与关页重开两处断言 `hall_entrances.js` 已加载（`window.createHallEntrances` 可用、脚本/样式标签均存在），并在 SW 预缓存断言中加入新 CSS/JS；日志新增 `STEP2_HALL_ENTRANCES_LOADED_OK`，缓存项 43→45。
  - 已推送 `origin feat/m17-ios-pwa-offline`，并用 `66f78bb` 与最终提交 `2265de4` 依次 `git merge --no-ff` 重新合入 `test/integration`（合并提交 `a8bb628`、`2962ca8`）；未推 `main`、未改 `supervisor_signoff`。
- **复测结果（`test/integration` 合并后）**：
  - 全量单测装/不装 PyMuPDF 各一次：不装 → **Ran 298 tests — OK (skipped=9)**；装（fitz 2.3 / MuPDF 1.28.7）→ **Ran 298 tests — OK (skipped=1)**。
  - Chrome 模拟断网：`node tests/m17_pwa_browser.js` → **`M17_BROWSER_OFFLINE_OK`**（`STEP1_ONLINE_OK {"cacheEntries":45}`、`STEP2_HALL_ENTRANCES_LOADED_OK`，R1 的 404 失败记录/后续落库、离线登出确认取消保留 3 条、空队列登出清库、地图/打卡/备注/路线重算/重开同步/iOS 提示全部保持通过）。
  - 门禁：`agent_guard.py check-branch` / `check-privacy` / `check-spec specs/m17-ios-pwa-offline` 全部 OK；公共文件改动行数 `backend/server.py` 29、`static/app.js` 29、`static/index.html` 5，均 ≤120；`node --check` 通过 `data_provider.js`、`sw.js`、`m17_pwa_browser.js`。
  - `specs/m17-ios-pwa-offline/testing.md` 已补充 R2 修复复测记录（两种 PyMuPDF 环境、45 项缓存、新增断言与门禁结果）。

请 Claude 复核！

---

## Claude 审核 R1（2026-12-19）

审核基线: ee8393ddceea10143e8e86c03e48c6a269515101

**结论：CHANGES_REQUESTED**（2 处离线同步数据问题，其余通过）

### 已核对通过
- 范围门禁：scope=offline 通过，公共文件 server.py 29 行、app.js 26 行、index.html 5 行，均未超 120 行。
- 全量测试：PyMuPDF 环境 267 项 OK（skipped=1），无 PyMuPDF 环境 267 项 OK（skipped=8）。
- `/data/<file>` 白名单：正则只放行 event_config、格库、路网、障碍、示例 CSV，`booths.local.csv`、`.env` 返回 404（测试日志可见），无路径穿越。
- Service Worker：所有 `/api/*` 直连网络不进缓存；导航走 stale-while-revalidate；激活时清旧版本缓存；`/sw.js` 带 `Service-Worker-Allowed` 与 no-cache。CSP 未改。

### 必须修改

**C1 离线队列遇到永久性错误会永久卡住（static/core/data_provider.js `replayPending`）**
重放时任何错误都直接 `return`，失败的那条留在队首。若错误是永久性的（例如离线期间该展位已在另一台设备被删除，`PATCH /api/booths/{id}` 返回 404；或字段校验 400），之后每次联网都会在同一条上失败，后面所有离线修改永远同步不上，用户只能看到反复的“同步失败”。
修改要求：区分网络错误/5xx（保留队列、稍后重试）和 4xx（该条移出队列，记入“同步失败记录”，状态条提示“有 N 条修改未能同步：展位已删除/校验失败”，并继续重放后面的条目）。补测试：队首一条 404 + 后面一条正常，重放后正常那条落库、队列清空、失败记录可见。

**C2 有待同步修改时退出登录会静默丢数据（static/core/idb_offline_ui.js 登出清库）**
登出时直接清空当前用户的快照和队列，离线改的“已买”/备注如果还没同步就会无提示丢失。
修改要求：登出前若 pendingCount > 0，先尝试同步；同步不了则弹确认“还有 N 条离线修改未同步，退出会丢失，确定退出？”，用户确认后才清库。补对应测试。

### 建议（不阻塞）
- `CACHE_NAME` 版本号目前靠手改，建议在 docs/deployment.md 的发布步骤里写明“改前端静态文件时同步改 sw.js 版本号”，否则旧 JS 会多留一次刷新。

修完后在同一分支提交，合进 test/integration，评审单状态改 FIXED_READY_FOR_REVERIFY 并更新 reviewed_commit。

---

## Claude 审核 R2（2026-12-19）

审核基线: 59152af0bd96e96a07dcb7a2d716bfe066169cd4（特性分支修复提交；评审单所填 41c840e 为集成合并提交，见 C3）

**结论：CHANGES_REQUESTED**（C1、C2 代码已修好；但审核版本不能按现状合入 main，需改基线并同步最新 main）

### 已核对通过
- **C1 已修复**：`replayPending` 对 404/400/422/409 等永久 4xx 移出该条、写入 `sync_failures` 并继续重放；网络错误、5xx、401、408、429 保留队列。浏览器端 `api()` 会带上 `err.status`，生产路径可正确分类。审核方独立脚本（真实 `data_provider.js` + 内存库）验证队列 `[正常, 404, 400, 500, 正常]`：第 1 条落库、404/400 记失败（展位已删除/校验失败）、停在 500 保留 2 条；再遇 401、断网仍保留；恢复后清空，失败记录按用户隔离。
- **C2 已修复**：登出先 `prepareLogout()`；有待同步项先尝试同步，仍有剩余才弹确认；取消则中止登出、数据与登录态保留。
- **Chrome 断网实测**：`node tests/m17_pwa_browser.js` → `M17_BROWSER_OFFLINE_OK`（404 记录、后两条落库、离线登出取消保留 3 条、空队列登出不弹确认并清库）。审核方另补「离线登出点确定」场景：弹出「还有 3 条离线修改未同步，退出会丢失，确定退出？」，确定后快照与队列清空、回到登录框。
- **全量测试（59152af，git 检出）**：装 PyMuPDF：Ran 269 tests — OK (skipped=1)；不装 PyMuPDF：Ran 269 tests — OK (skipped=8)。`check-privacy`、`check-spec specs/m17-ios-pwa-offline` OK。
- **范围门禁**：`main..59152af` 只改 offline 范围文件与公共文件，`server.py` 29 行、`app.js` 29 行、`index.html` 5 行，均 ≤120。

### 必须修改

**C3 `reviewed_commit` 不能填集成合并提交 41c840e**
41c840e 是 `test/integration` 上的合并提交，它的历史里还带着 M20 第 3 期（`phase-m20-p3`，状态 READY_FOR_REVIEW，未审）以及分馆入口修复等内容。看板合入脚本会按 `reviewed_commit` 整体合入：现状下会被「审过的版本里包含另一项还没通过审核的内容（phase-m20-p3-review.md）」拦下；即便不拦，也会把 venue/editor 范围的文件一起带进 main，触发范围门禁。AGENTS.md §2.3、§4.5 第 4 条明确要求填特性分支提交。
修改要求：`reviewed_commit` 改为 `feat/m17-ios-pwa-offline` 上的提交（见 C4，同步 main 后的新提交）。

**C4 特性分支需同步最新 main 并解决冲突**
审核期间 main 已合入分馆入口修复（`14468a6`/`59fbeb9`）。59152af 与最新 main 三方合并有冲突：
- `static/core/data_provider.js` `planRoute`：main 新增 `visitStarts/visitEnds/orderedIds` 走 `POST /api/route`，本分支加了离线回退。需两者都保留，离线时把这三个参数传给 `offlinePlanRoute`（41c840e 里的解法可参考）。
- `static/index.html`：两行样式表都保留（`hall_entrances.css` 与 `/offline.css`）。
- 另外 `static/sw.js` 的 `PRECACHE_URLS` 需补 `/hall_entrances.css`、`/core/hall_entrances.js`，并递增 `CACHE_VERSION`，否则「预热离线包」后首次离线打开可能缺分馆入口脚本/样式。浏览器断网用例补一条断言：离线启动时 `hall_entrances.js` 已加载。
按 AGENTS.md §4.5 第 5 条「后合入方负责同步」：在特性分支上合入（或 rebase）最新 `origin/main`，解决冲突后提交并推送，用新提交重新合入 `test/integration`，复跑全量测试（装/不装 PyMuPDF 各一次）和 `node tests/m17_pwa_browser.js`，更新 `testing.md`。

修完后评审单 `reviewed_commit` 填该新特性分支提交，状态改 FIXED_READY_FOR_REVERIFY。

---

## Claude 审核 R3（2026-12-19）

审核基线: 2265de4dfb4e2dd8c904f3b898b1f41df9f30072

**结论：APPROVED_TERMINATE**

### 核对结果
- **C3 已修复**：`reviewed_commit` 为特性分支 `feat/m17-ios-pwa-offline` 最新提交 2265de4，是 `origin/test/integration` 的祖先；最新 main（942e994）是它的祖先；未审的 M20 第 3 期基线 7d353b2 不在其历史中，看板前置依赖门禁不会拦截，也不会夹带其他单子。
- **C4 已修复**：特性分支以普通合并同步 main（66f78bb，未强推），与最新 main 三方合并无冲突。`planRoute` 同时保留 `visitStarts/visitEnds/orderedIds`（POST `/api/route`）与离线回退，离线时三参透传给 `offlinePlanRoute` 再交给同构路由；`index.html` 两行样式表都在；`sw.js` 预缓存补 `/hall_entrances.css`、`/core/hall_entrances.js`，`CACHE_VERSION` 升到 `2026-12-19-2`。
- **范围门禁**：`main..2265de4` 只含 offline 范围文件与公共文件，`server.py` 29 行、`app.js` 29 行、`index.html` 5 行，均 ≤120。
- **C1/C2 回归**：审核方独立队列脚本（404/400 记失败并继续、500/401/断网保留、恢复后清空、按用户隔离）结果与 R2 一致。
- **Chrome 断网实测**（2265de4 检出）：`node tests/m17_pwa_browser.js` → `M17_BROWSER_OFFLINE_OK`，缓存 45 项且无 `/api/*`，`STEP2_HALL_ENTRANCES_LOADED_OK`。
- **全量测试**（2265de4 git 检出）：装 PyMuPDF：Ran 294 tests，skipped=1；不装 PyMuPDF：Ran 294 tests，skipped=9。两次唯一失败均为 `test_tc_m13_08_performance_benchmark`（40 摊位规划耗时须 <500ms），原因是审核时本机负载很高（load average 12–18）：同一用例在最新 main 942e994 上同样超时，在 2265de4 上单独重跑有一次通过；本单未改寻路代码。其余全部通过。`check-privacy`、`check-spec specs/m17-ios-pwa-offline` OK。

### 建议（不阻塞）
- 测速用例在机器繁忙时会误报，后续可考虑放宽阈值或改为取多次中位数（归 venue）。
- 同步失败记录目前只在退出登录时清除，后续可在抽屉里加「清除失败记录」。

#### 合入说明（给 jing）
- **改了什么**：网页版可以添加到 iPhone 主屏幕离线使用。断网时地图、清单和路线照常打开，离线勾「已买」、改备注会先存在手机里，联网后自动同步；同步不上的条目（比如摊位已被删）会单独提示，不会卡住其他修改；有未同步修改时退出登录会先确认。
- **为什么**：M17 第 1 期，场内信号差时也要能用。
- **影响范围**：新增离线缓存、手机本地存储和离线状态栏；后端只加了离线缓存所需的文件入口。M17 第 2 期（iOS 安装包打包）未做，规格目录暂不归档。

### 主管终审 · 2026-12-19 17:23（看板按钮）
jing 于 2026-12-19 17:23 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
