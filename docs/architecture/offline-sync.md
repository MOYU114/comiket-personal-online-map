# 离线、启动与同步

> 本文是 [架构总览](./README.md) 的分篇。新增或改动本领域的模块时，在这里补一段：写清模块文件、数据流，以及 Web 和离线端分别怎么做。

Android 离线端、iOS 与浏览器 PWA 离线、页面启动的可靠性，以及账号与云端同步。现场弱网下先保证能看，网络失败不清空本地数据，见 [宪章](../constitution.md) 第 1、5 条。

## 离线端
- **M3（Android 离线端）**：依赖 M1 + M2 完成后的移动端矢量体验，引入同构 JS 寻路引擎、`DataProvider` 适配层与 Capacitor Android 工程 + GitHub Actions APK 自动打包。
- **M17（iOS PWA 离线增强，Phase 1）**：面向 iPhone Safari「添加到主屏幕」的零费用离线方案（Phase 2 Capacitor TestFlight 打包本单不做）。`static/sw.js` 以 `cmk-static-v<version>` 版本化缓存缓存应用壳与四张官方矢量底图、`booth_cells_C109.json`、`nav_graph_C109.json` 与全部前端 JS/CSS，激活时清理旧版缓存；`/api/*` 一律不写入 Cache Storage（`/api/auth/*`、`/api/cloud/*`、`/api/booths` 等严格 Network-Only）。`static/core/idb_store.js` 负责按登录用户 ID 隔离的 IndexedDB 快照、`pendingOps` 写队列、永久 4xx 同步失败记录（`sync_failures`，DB v2）与登出清库；`static/core/data_provider.js` 的 Web Provider 在断网时读取快照、把局部 `PATCH`（已买/备注等）按序入队并复用同构 `router.js` 重算路线，恢复联网后按序重放并刷新快照；遇网络/5xx/401/408/429 保留队列稍后重试，遇 404/400 等永久 4xx 记录原因并继续重放后续条目。`static/core/idb_offline_ui.js` 注册 Service Worker、展示上次同步时间/待同步数/未同步修改数及原因、提供「预热离线包」「立即同步」与登出前先同步/未同步确认、仅 iOS Safari 非独立模式可见的可关闭「添加到主屏幕」提示；样式位于 `static/offline.css`。`backend/server.py` 仅对白名单公开数据文件开放只读 `/data/<file>`（供 Service Worker 缓存），并为 `/sw.js` 设置 `Service-Worker-Allowed: /` 与 `no-cache`，不改动 CSP。

## 启动可靠性
- **P0 修复（2026-12-19，部署后手机空白）**：`backend/server.py` 启动时对 `static/` 全部文件与 `data/*.json|*.svg` 计算内容哈希（`compute_build_id`，可用环境变量 `CMK_BUILD_ID` 覆盖），下发 `/sw.js` 与 `/index.html` 时替换 `__CMK_BUILD__` 占位符。Service Worker 缓存名含该哈希，任何前端或数据改动都会让 `sw.js` 字节变化，触发新 SW 安装（`cache: "reload"` 预缓存）并清理旧缓存；导航与应用壳改为 Network-First（4 秒超时后才回退缓存），在线时页面始终与当前部署的 API 匹配，离线仍用同一版本的完整预缓存；`index.html` 引用的每个脚本/样式都必须在预缓存清单内（测试强制）。`static/core/startup_guard.js` 在所有样式与脚本之前加载：启动前出现同源脚本错误或加载失败、或 `boot()` 失败时，在线则自动清掉 Service Worker 与 `cmk-static-v*` 缓存并重新加载一次（同一构建同一标签页只做一次，不碰 IndexedDB 中的清单与离线修改），再失败或离线时显示「页面没有正常加载」面板（修复并重新加载 / 重新加载），不再留下空白主界面。`/api/auth/me` 新增 `session_expired`（带了会话 cookie 但服务器不认），前端据此明确提示「登录状态已过期，请重新登录」。
- **M28（浏览器启动可靠性）**：服务端按静态内容签发 `X-Cmk-Build`，HTML 引用同代 JS/CSS。SW 仅处理静态白名单，完整安装后写 ready 标记，核心外壳不完整则安装失败且不 `skipWaiting`；缓存读取上限 1.1 秒，同代网络补读上限 4 秒。`static/core/startup_guard.js` 按 navigation、core、config、identity、booths、route、interactive 分阶段显示进度与恢复入口；`static/core/pwa_startup.js` 提供 `withTimeout`、`retryRead`、`mark`、`fail`，对配置、身份、清单等白名单 GET 执行 8+7 秒预算，写请求不重试。公开配置与会话绑定的 IDB 快照并行恢复；离线身份只用于本地展示，不授予写权限，恢复在线先核验账号；标签页绑定与 IDB 双身份检查防止跨账号串数据。启动事件经 `comiket:pwa-startup` 事件和最多 32 条的内存记录暴露，不上报网络、不含个人信息。首次未受控导航须结合浏览器 Navigation Timing 和入口日志诊断。

## 账号与云端同步
- **M6（Google 登录与本人授权同步）**：登录可切换账号；云盘与表格只使用本人授权（`drive.file`），服务端快照备份独立运行。`backend/storage.py` 只是旧 CSV 存储的兼容层。
- **个人表格绑定**：`backend/sync_settings.py` 在 SQLite 初始化时仅保留有本人授权标记的表格目标，不更改规划偏好或摊位。`backend/cloud_sync.py` 使用本人 `drive.file` 授权访问表格，数据库快照独立运行。切换表格时自动推送默认关闭。

## M36 本人确认计划与本机草稿

- `static/core/idb_drafts.js` 按用户、活动、日期分开保存确认计划和编辑草稿。Web/PWA 的 `static/app.js` 在清单首画后先读本机计划，IndexedDB 读取超过 500 毫秒则沿用清单顺序，再经 M31 核对服务端版本。同参动线复用原请求，不设置服务端动线超时。清单、账号、活动、日期、会话代次和编辑状态发生变化时丢弃迟到结果。M31 的 `static/core/pwa_startup.js` 保留原有启动和网络隔离，在恢复离线身份前再核对配置对象。全屏编辑时由 `static/offline.css` 临时隐藏连接与路网浮层，避免遮挡途经点操作，关闭后原状态重新可见。
- `static/core/route_editor_ui.js` 创建编辑器时绑定存取按钮。恢复只生成预览，断网时由 `static/core/data_provider.js` 调用 `static/core/route_plan.js` 的本地编辑校验。M29 复用同一套控制点、途经点、停留和障碍检查。路网版本不明、票种改变或站点缺图均丢弃旧几何，保留原稿。M34 接口可用时一并恢复自选端点。原生确认仍使用 SQLite。
- `static/sw.js` 预缓存四馆 SVG、公开格表、路网和应用壳。`scripts/sync_mobile_assets.py` 复制相同的正式资源并重写移动包相对路径。个人数据不进 SW。南馆缺图遵守 M32 判定，区域待发队列仍由 M30 管理。

## M31-A 动线等待

Web 与 PWA 共用 `static/core/pwa_startup.js` 的在途表，GET/POST `/api/route` 按账号代次、活动、清单、日期和参数合并，响应后清理，无启动截止和自动重试。`static/app.js` 先画清单，刷新序号隔离旧结果，失败在当前页重试。原生本地计算不经过此表。

M32：static/core/pwa_startup.js 只对活动、版本一致且有效 maps 缺少 s12 自有键的显式可选馆记录 missing。在线与离线共用当日判定，保留全部清单，只有其他目标可用才继续；双端 router 过滤缺图馆。损坏图照常隔离。
