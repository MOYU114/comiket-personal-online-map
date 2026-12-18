# M3 · Android 离线 App + 本地 SQLite — 详细设计

## 1. 共享核心与存储抽象（DataProvider）
- 在 `static/core/` 中实现纯 ES 模块：
  - `coords.js`：与 `backend/coords.py` 一致的展位号解析与档位识别（shutter/wall/corner/island）；
  - `router.js`：与 `backend/router.py` 一致的走廊 Dijkstra + 热度/时间感知路由引擎；
  - `data_provider.js`：统一异步接口（`listBooths`, `upsertBooth`, `patchBooth`, `deleteBooth`, `saveRouteOrder`, `importCsv`, `exportCsv`, `exportMarkdown`, `planRoute`）：
    - Web 环境自动选用 `WebApiProvider`；
    - Android Capacitor 原生环境自动选用 `AndroidSqliteProvider`。
- **Offline-First 同步策略（以本地离线 SQLite 为单一事实源 Source of Truth）**：
  - 本地 SQLite 维护单调递增 `sync_version` 与 `updated_at`，作为权威最新版本；
  - 用户开启云同步（手动同步或后续自动同步）时，默认**以本地离线版本覆盖推送至云端 / Google Sheets**；若云端版本出现异常或冲突，始终以本地离线版本覆盖为准；
  - 仅在用户**显式点击「从云端初始化/覆盖本地」**（例如换新机首次导入）时才从云端拉取覆盖本地。

## 2. Android 工程与自动化打包
- 仓库新增 `mobile/`（Capacitor 配置 + `android/` 工程骨架 + 资源同步脚本 `scripts/sync_mobile_assets.py`）。
- 扩展 `.github/workflows/ci-release.yml` 增加 `android-apk` Job（Ubuntu + JDK 17 + Android SDK + Gradle Assemble），合入 `main` 或打标签时自动上传可安装 APK 至 GitHub Releases。
