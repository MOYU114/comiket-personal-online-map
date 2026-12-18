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
