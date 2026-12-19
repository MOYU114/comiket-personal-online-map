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
