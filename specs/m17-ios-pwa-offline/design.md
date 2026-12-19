# M17 详细设计文档：iOS PWA 离线增强与可选 TestFlight 打包

## 1. Phase 1：iOS PWA 离线架构

```text
iPhone Safari (Standalone PWA)
  ├── static/icon-180.png / icon-192.png / icon-512.png (apple-touch-icon + manifest)
  ├── static/sw.js (Service Worker — 静态壳 + 地图 SVG + 坐标/导航 JSON 缓存)
  │     ├── App Shell (index.html, styles/mobile CSS, app/core JS): Stale-While-Revalidate
  │     ├── Immutable Map Assets (/maps/*.svg, booth_cells_*.json, nav_graph_*.json): Cache-First + 版本号 key
  │     └── API (/api/*): Network-First，断网回退至 IndexedDB 本地快照
  └── static/core/data_provider.js (扩展 Web IndexedDB 离线写队列)
        ├── 在线读取 /api/booths 后顺带写入 IndexedDB 快照 + lastSyncedAt
        ├── 断网时读快照、打卡/改状态写入本地 pendingOps 队列并即时更新 UI
        └── 恢复在线（online 事件 / 手动「立即同步」）按序重放 pendingOps 并刷新快照
```

### 1.1 图标与 Manifest 补全
- 由 `static/icon.svg` 离线生成 `static/icon-180.png`（`apple-touch-icon`）、`static/icon-192.png`、`static/icon-512.png`（标准 PNG，无透明背景圆角问题）；
- `static/index.html` 将 `<link rel="apple-touch-icon" href="/icon.svg">` 改为 `/icon-180.png`；
- `static/manifest.json` 保留 SVG 图标并补充 `192x192` 与 `512x512` PNG 声明。

### 1.2 Service Worker（`static/sw.js`）与安全边界
- 后端 `backend/server.py` 以 `Content-Type: application/javascript` 与 `Service-Worker-Allowed: /`、`Cache-Control: no-cache` 提供 `/sw.js`；
- **严禁缓存任何认证凭证或跨用户响应**：`/api/auth/*`、`/api/cloud/*` 永远 `Network-Only`；`/api/booths` 原始 HTTP 响应不进 Cache Storage，仅由应用层在校验当前登录用户 ID 后存入 `IndexedDB`（登出时立即清空该用户本地缓存，杜绝同设备串号）；
- 静态缓存采用显式版本前缀 `cmk-static-v<version>`，激活阶段自动清理旧版缓存。

### 1.3 iOS 安全区与安装引导
- 复核 `static/mobile.css` 顶栏与底部导航栏的 `env(safe-area-inset-top)` / `env(safe-area-inset-bottom)` 适配，避免 iOS Standalone 模式下被灵动岛或底部 Home Indicator 遮挡；
- 仅在 `isIOSSafari && !navigator.standalone && !dismissed` 时在抽屉/顶栏展示一次简洁引导（「Safari 分享 → 添加到主屏幕即可离线使用」）。

## 2. Phase 2（可选）：Capacitor 6 iOS TestFlight 打包
- 在 `mobile/package.json` 增加可选依赖与脚本（`@capacitor/ios`、`cap:add:ios`、`cap:sync:ios`）；
- 复用 M3 `scripts/sync_mobile_assets.py` 与 `@capacitor-community/sqlite`（该插件原生同时支持 Android 与 iOS）；
- 提供 `docs/ios-testflight.md` 记录本机 Mac Xcode Archive → TestFlight 内部测试发布步骤（无需配置 GitHub Actions macOS runner，零额外 CI 费用）。

## 3. 边界情况与风险
- **iOS Safari 7 天缓存回收**：在设置/同步角标处展示 `离线包已就绪（上次同步：MM-DD HH:mm）` 与「一键预热离线包」按钮，方便参展前一天主动刷新。
- **离线写冲突**：回放 `pendingOps` 时以最后修改时间戳/单字段 PATCH（如 `bought` 布尔值）为主，避免整条覆盖线上新备注；同步失败保留队列并提示用户。
- **登出清理**：调用 `/api/auth/logout` 时强制清空当前用户的 `IndexedDB` 清单快照与 `pendingOps`。


## 4. 实现落地记录（2026-12-19，Phase 1）
- **图标与 Manifest**：新增不透明 RGB PNG `static/icon-180.png` / `icon-192.png` / `icon-512.png`（纯 Python 离线栅格化，无第三方依赖）；`index.html` 的 `apple-touch-icon` 指向 `/icon-180.png`，`manifest.json` 保留 SVG 并声明 `192x192`、`512x512` PNG。
- **Service Worker 与公开静态数据**：`static/sw.js` 预缓存应用壳、3 张 SVG 底图、`booth_cells_C109.json`、`nav_graph_C109.json`、全部前端 JS/CSS 与图标；缓存前缀 `cmk-static-v` + 版本号，激活删除旧版本缓存；所有 `/api/*`（尤其 `/api/auth/*`、`/api/cloud/*`、`/api/booths`）不写入 Cache Storage。`backend/server.py` 新增只读白名单 `/data/<file>` 路由供缓存公开数据，并为 `/sw.js` 返回 `application/javascript`、`Service-Worker-Allowed: /`、`Cache-Control: no-cache`。
- **IndexedDB 与离线队列**：独立模块 `static/core/idb_store.js`（IndexedDB 封装 + 纯函数补丁/重放工具 + 测试用内存实现）；`data_provider.js` 的 Web Provider 扩展快照缓存、按当前登录用户 ID 校验、离线局部 PATCH 入队、`online` 后按序重放、离线用 `router.js` 重算路线、`clearLocalCache()` 清库。`static/core/idb_offline_ui.js` 负责 SW 注册、离线状态条/抽屉控制、`/api/config` 与 `/api/auth/me` 的 IndexedDB 离线回退、`/api/booth-cells`/`/api/nav-graph` 的静态数据回退及 iOS 引导；样式统一在 `static/offline.css`。
- **安全区与引导**：现有 `mobile.css` 顶栏/底部导航安全区适配复核通过；新增状态条、引导条与抽屉面板均在 `offline.css` 使用 `env(safe-area-inset-*)`。iOS Safari 非独立模式提示只在检测条件成立时显示并可关闭（`localStorage` 记录）。
- **测试**：`tests/test_pwa_offline.py` 覆盖静态资产/头/白名单、隐私缓存策略、iOS 提示判定与 Node 离线入队/重开/重放/登出清理；`tests/m17_pwa_browser.js` + `tests/m17_offline_fixture.py` 用 Chrome CDP 模拟断网完成重开看图、离线打卡/备注、路线重算、恢复联网同步与登出清库实测。

### R1 评审修复补充（2026-12-19）
- **C1 永久性 4xx 不再卡死队列**：`data_provider.js` 的 `replayPending` 区分可重试错误（网络错误、5xx、401 会话过期、408/429）与永久性 4xx；永久性 4xx（如 404 展位已删除、400 校验失败）写入 IndexedDB v2 新增的 `sync_failures` 存储后移除当前条目并继续重放后续条目，状态条显示「有 N 条修改未能同步：展位已删除/校验失败」，失败记录随登录用户隔离并在登出清库时清除。
- **C2 登出前同步/确认**：`idb_offline_ui.js` 新增 `prepareLogout()`，登出前若 `pendingCount > 0` 先尝试同步；仍未能清空待同步队列时弹确认「还有 N 条离线修改未同步，退出会丢失，确定退出？」，取消则保留登录态与本地数据，确认后才继续服务端登出并清库。
