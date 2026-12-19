---
phase: phase-m17-p1
specs:
  - specs/m17-ios-pwa-offline
branch: feat/m17-ios-pwa-offline
integration_branch: test/integration
scope: offline
reviewed_commit: ee8393ddceea10143e8e86c03e48c6a269515101
round: 1
status: CHANGES_REQUESTED
spec_partial: true
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T15:45:00+08:00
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

（待 Claude 首轮审查意见后按需补充。）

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
