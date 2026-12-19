# M17 测试文档（Testing Plan & Verification Log）

## 1. 测试用例设计

| 用例编号 | 类别 | 验证内容与通过标准 |
| :--- | :--- | :--- |
| **TC-M17-01** | 静态资产与路由 | `GET /sw.js`、`GET /manifest.json`、`GET /icon-180.png`、`GET /icon-192.png`、`GET /icon-512.png` 均返回 `200` 及正确 MIME Type；`manifest.json` 为合法 JSON 且含 PNG 图标。 |
| **TC-M17-02** | 隐私与缓存隔离 | 校验 `static/sw.js` 策略显式排除 `/api/auth/*`、`/api/cloud/*` 与 `/api/booths` HTTP 缓存；登出逻辑触发本地 `IndexedDB` 清空。 |
| **TC-M17-03** | 离线写队列回放 | 模拟断网状态修改摊位 `bought` / `note`，验证 `pendingOps` 正确持久化；模拟网络恢复后按序重放并清空队列，无重复或丢失。 |
| **TC-M17-04** | 真机 iPhone Safari 飞行模式验收 | 在 iPhone Safari 添加到主屏幕 → 预热离线包 → 开飞行模式杀进程重开 → 正常显示三馆地图、半格高亮、打卡与路线规划；关飞行模式后自动同步回服务端。 |
| **TC-M17-05** | 回归与门禁 | `python3 -m unittest discover -s tests` 全绿；`agent_guard.py check-branch / check-privacy / check-spec specs/m17-ios-pwa-offline` 全部 OK。 |

## 2. 实测记录
- **2026-12-19（Planner 阶段）**：纯 Spec 四件套定稿，列入 P2 远期排期（排在 M13–M16 之后）。
- **2026-12-19（Phase 1 实现 · `feat/m17-ios-pwa-offline`，基于 `origin/main` `51145e7`）**：
  - **T1–T5 全部实现**；Phase 2（Capacitor iOS TestFlight 工程与文档）按约定不做，评审单标记 `spec_partial: true`。
  - **静态与接口核对**：`GET /sw.js`（`application/javascript` + `Service-Worker-Allowed: /` + `no-cache`）、`/manifest.json`（192/512 PNG + SVG + share_target）、`/icon-180.png`/`icon-192.png`/`icon-512.png`（合法不透明 RGB PNG，尺寸 180/192/512）均 200；`/data/` 白名单公开文件 200，`booths.csv`、`comiket.db`、`../` 等一律 404；CSP 与 `srv.CSP_POLICY` 完全一致（未放宽）。
  - **自动化单测**：`python3 -m unittest discover -s tests -q`（当前环境**未安装 PyMuPDF/fitz**）实测 **Ran 267 tests — OK (skipped=8)**；8 个跳过为 7 个 `test_m11_pdf_export` PyMuPDF 可选用例 + 1 个 `test_m21_booth_selector` 需 `M21_BROWSER`/Playwright 的可选用例，零失败零错误。`node --check` 覆盖 `static/sw.js`、`static/core/idb_store.js`、`static/core/idb_offline_ui.js`、`data_provider.js`、`app.js`；`tests/test_pwa_offline.py` 新增 7 项（静态/隐私/白名单/样式接线/Chrome 测试脚本语法/iOS 提示判定/Node 离线队列与重放）全部通过。
  - **Chrome 模拟断网实测**：`node tests/m17_pwa_browser.js`（Chrome 159 headless + CDP `Network.emulateNetworkConditions` 离线，本地临时 SQLite 夹具）通过，日志 `M17_BROWSER_OFFLINE_OK`，覆盖：
    1. 在线首开注册 SW、`cmk-static-v*` 缓存 43 项（含 3 张 SVG 底图、`booth_cells_C109.json`、`nav_graph_C109.json`、JS/CSS/图标），Cache Storage 中零 `/api/*` 条目；
    2. 断网刷新：应用壳由缓存启动、地图 `<image href="/maps/e123.svg">` 正常渲染、离线读取 IndexedDB 快照并用同构引擎重算路线（`route.offline=true`、2 站）；
    3. 断网打卡「已买」+ 修改备忘：写入 IndexedDB `pendingOps`（依次 `{bought:true}`、`{memo:"离线备注甲"}`），UI 立即可见且路线重算，状态条显示上次同步时间与「待同步 2 条」；
    4. 关闭页面后新开页面继续离线：地图/清单/离线修改与待同步队列均保留；
    5. 恢复联网后自动重放（仅提交改动字段，不覆盖其他字段），服务端 `GET /api/booths` 确认已买与备忘已落库、队列清空、无 `/api/*` 进入缓存；
    6. 点击「退出登录」后当前用户 IndexedDB 快照、pending 队列与缓存登录资料全部清空；
    7. iOS Safari UA（非独立模式）显示可关闭「添加到主屏幕」提示，关闭后不再重复弹出。
  - **门禁**：`python3 scripts/agent_guard.py check-branch` / `check-privacy` / `check-spec specs/m17-ios-pwa-offline` 全部 OK；公共文件改动行数（`scripts/agent_guard` scope 门禁统计）均 ≤120 行（`backend/server.py` 29、`static/app.js` 26、`static/index.html` 5）。
  - **Claude R1 修复复测（C1/C2）**：
    - 全量单测：`python3 -m unittest discover -s tests -q` → **Ran 269 tests — OK (skipped=8)**（新增 2 项：`test_tc_m17_05_replay_permanent_4xx_records_failure_and_continues`、`test_tc_m17_06_logout_syncs_first_and_confirms_unsynced_queue`；跳过仍为 PyMuPDF/Playwright 可选用例）。
    - C1 覆盖：队首 404 + 后续正常 PATCH → 正常条目落库、队列清空、`sync_failures` 持久化记录（`status=404`、`reason=展位已删除`、原 patch 保留）、状态条显示「有 1 条修改未能同步：展位已删除」；400 校验失败记录 `校验失败` 且后续条目仍同步；500 保留队列且不记失败，重试成功后清空；失败记录按用户隔离且重开仍可见。
    - C2 覆盖：有待同步时登出先尝试同步；同步失败弹确认「还有 N 条离线修改未同步，退出会丢失，确定退出？」，取消后保留登录态/快照/队列，确认后才允许登出并由 `clearAfterLogout()` 清库；同步成功时无需确认且直接清空队列。
    - Chrome 模拟断网实测 `node tests/m17_pwa_browser.js` → `M17_BROWSER_OFFLINE_OK`（更新：待同步队列新增队首不存在摊位，联网重放 1 条 404 记入失败记录且后 2 条正常落库，状态条显示失败原因；离线登出弹确认取消后保留 3 条队列与登录态；空队列登出不再确认并清空快照/队列/失败记录；其余地图、离线打卡/备注、路线重算、iOS 提示步骤保持通过）。
- **2026-12-19（Claude R2 复审修复 · C3/C4，分支提交 `66f78bb`）**：
  - **C3**：评审单 `reviewed_commit` 由 `test/integration` 合并提交 `41c840e`（携带未审的 M20 第 3 期）改为特性分支提交 `66f78bb...`；按 AGENTS.md §2.3、§4.5，`reviewed_commit..HEAD` 仅含 `docs/reviews/` 变更，看板合入不再被未审内容拦下。
  - **C4 同步 main 与冲突解决**：在 `feat/m17-ios-pwa-offline` 上普通合入最新 `origin/main`（`942e994`，含分馆入口修复 `602693b`），不强推；`static/core/data_provider.js` 的 `planRoute` 同时保留 main 的 `visitStarts/visitEnds/orderedIds`（POST `/api/route`）与离线 catch 回退，离线时把三个参数一并传给 `offlinePlanRoute`，再由同构 `router.planRoute` 消费；`static/index.html` 同时保留 `/offline.css` 与 `./hall_entrances.css` 两行样式表；`static/sw.js` 的 `PRECACHE_URLS` 补 `/hall_entrances.css`、`/core/hall_entrances.js`，`CACHE_VERSION` 递增为 `2026-12-19-2`（activate 自动清旧版缓存）。
  - **新增断言**：`tests/m17_pwa_browser.js` 的 `assertHallEntrancesLoaded()` 在断网刷新与关页重开两处校验 `hall_entrances.js` 已加载（`window.createHallEntrances` 可用、脚本/样式标签均在），并断言 SW 预缓存含新 CSS/JS；日志新增 `STEP2_HALL_ENTRANCES_LOADED_OK`，缓存项由 43 增至 **45**，`Cache Storage` 仍零 `/api/*`。
  - **全量单测（两种环境各一次，`test/integration` 合并提交 `a8bb628`）**：
    - 不装 PyMuPDF：`python3 -m unittest discover -s tests -q` → **Ran 298 tests — OK (skipped=9)**（8 项 PyMuPDF 可选用例 + 1 项 Playwright 可选用例）。
    - 装 PyMuPDF（`pip install PyMuPDF`，fitz 2.3/MuPDF 1.28.7）：→ **Ran 298 tests — OK (skipped=1)**（仅 Playwright 可选用例）。
  - **Chrome 模拟断网实测**：`node tests/m17_pwa_browser.js` → **`M17_BROWSER_OFFLINE_OK`**（`STEP1_ONLINE_OK {"cacheEntries":45}`、`STEP2_HALL_ENTRANCES_LOADED_OK`，其余 R1 修复场景与地图/打卡/备注/路线重算/重开/同步/登出/iOS 提示全部保持通过）。
  - **门禁**：`agent_guard.py check-branch` / `check-privacy` / `check-spec specs/m17-ios-pwa-offline` 全部 OK；公共文件改动行数 `backend/server.py` 29、`static/app.js` 29、`static/index.html` 5，均 ≤120；`node --check` 通过 `data_provider.js`、`sw.js`、`m17_pwa_browser.js`。
