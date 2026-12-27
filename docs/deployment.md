# 部署指南

本文面向想自己运行或托管 Comiket Planner 的人。普通使用说明见 [README](../README.md)。

## 1. 本地直接运行

需要 **Python 3.10+**，核心网页功能无需任何第三方依赖：

```bash
git clone https://github.com/MOYU114/comiket-personal-online-map.git
cd comiket-personal-online-map
python3 app.py --port 8780 --open
```

数据保存在 `data/comiket.db`（SQLite，已加入 `.gitignore`）。

### 可选依赖：PDF 矢量导出与云端运行（`requirements-cloud.txt`）

如需启用 **「📄 导出路线图 PDF」**（`GET /api/export/pdf`）或在 Cloud Run 环境中运行，请安装 `requirements-cloud.txt`：

```bash
pip install -r requirements-cloud.txt
```

其中包含：
- `google-auth>=2.29.0`、`requests>=2.31.0`：用于 Google 登录与云盘同步。
- `pymupdf>=1.24.0`（PyMuPDF / `fitz`）：内置 MuPDF 引擎与 CJK 字体，用于纯 Python 矢量路线图 PDF 导出，无需安装无头浏览器。Docker 镜像（`Dockerfile`）已默认安装该依赖。

> **PyMuPDF 许可说明（AGPL-3.0）**：PyMuPDF（MuPDF）采用 **GNU AGPL-3.0** 开源协议（或 Artifex 商业许可）。若基于本项目二次修改并对外提供包含 PyMuPDF 的网络服务或分发构建产物，请遵守 AGPL-3.0 相应条款（如向网络用户提供对应源码，本开源仓库本身已公开源码），或向 Artifex 购买商业许可。

## 2. 环境变量

复制 `.env.example` 为 `.env` 后按需填写：

| 变量 | 作用 |
| :--- | :--- |
| `PORT` | 监听端口（默认 `8780`） |
| `DB_PATH` | 自定义 SQLite 路径（默认 `data/comiket.db`） |
| `CMK_BUILD_ID` | 可选：覆盖前端缓存构建号（默认按 `static/` 与 `data/` 内容哈希自动计算，每次部署自动刷新手机端离线缓存） |
| `ALLOW_REGISTRATION` | 是否允许新用户注册（`true` / `false`） |
| `GOOGLE_OAUTH_CLIENT_ID` | Google OAuth 2.0 Web Client ID；填写后开启 Google 登录与本人云盘同步 |
| `GOOGLE_PICKER_API_KEY` | 可选，限制 Referrer 的浏览器 API Key；填写后显示「📂 从云盘选择表格」，不填时用户仍可「一键新建表格」 |
| `GCS_BUCKET` / `GCS_DB_OBJECT` | Cloud Run 上用于持久化 SQLite 快照的 GCS 桶与对象名（默认 `comiket.db`） |
| `GOOGLE_SERVICE_ACCOUNT_JSON` / `GOOGLE_ACCESS_TOKEN` | 仅在 Cloud Run 之外访问 GCS 时需要 |
| `TRUST_PROXY` | 部署在反向代理之后时设为 `true`，信任代理转发的客户端信息 |

## 3. Docker Compose（VPS / NAS / 本地容器）

```bash
cp .env.example .env
docker compose up -d --build
```

容器默认挂载 `./data:/app/data`，所有用户数据持久化到宿主机的 `data/comiket.db`。

## 4. Google Cloud Run + GCS 持久化

Cloud Run 容器缩容后文件系统会重置。配置 `GCS_BUCKET` 后，容器启动时会从 GCS 拉取 `comiket.db`，每次数据变动后再防抖备份快照回 GCS（通过 GCP Metadata Server 取凭据，无需静态密钥）。

1. 在 GCP 创建私有存储桶（例如 `my-comiket-planner-db`），给 Cloud Run 的 Service Account 授予该桶的 **Storage Object Admin** 权限。
2. 一键部署（默认东京节点 `asia-northeast1`）：

   ```bash
   GCS_BUCKET="my-comiket-planner-db" \
   GOOGLE_OAUTH_CLIENT_ID="xxx.apps.googleusercontent.com" \
   ALLOW_REGISTRATION=true \
   ./deploy/cloudrun.sh <你的_GCP_PROJECT_ID> asia-northeast1
   ```

   可选：`CLOUD_RUN_SA` 指定运行用的 Service Account，第三个参数可自定义服务名。

## 5. 开启 Google 登录与本人云盘同步

1. 在 Google Cloud Console 启用 **Google Sheets API**（使用 Picker 时再启用 **Google Picker API**）。
2. 创建 **OAuth 2.0 Web Client ID**，把站点域名（如 Cloud Run 域名、`http://127.0.0.1:8780`）加入 *Authorized JavaScript origins*。
3. 配置 OAuth 同意屏幕，申请的范围是 `openid` 与 `https://www.googleapis.com/auth/drive.file`（只能访问本应用创建或用户亲自选择的文件）。
4. 设置 `GOOGLE_OAUTH_CLIENT_ID`，需要 Picker 时再设置 `GOOGLE_PICKER_API_KEY`。

云盘同步仅使用本人单文件授权。未配置 Picker 时可直接新建并写入个人表格，详见 [接口说明](api.md)。

## 6. Android 离线 App

App 基于 Capacitor，把 `static/` 下的网页、矢量地图和前端寻路引擎打包进 APK，数据存放在手机本地 SQLite。

- **自动构建与正式签名**：`.github/workflows/ci-release.yml` 的 `android-apk` Job 会构建 APK；配置 GitHub Actions Secrets（`ANDROID_KEYSTORE_BASE64`、`ANDROID_KEYSTORE_PASSWORD`、`ANDROID_KEY_ALIAS`、`ANDROID_KEY_PASSWORD`）后自动执行 `./gradlew assembleRelease`（开启 v1/v2/v3 正式签名并执行 `apksigner` 验签），推送 `v*` 版本标签时强制校验签名密钥并将 `comiket-planner-<tag>-android.apk` 附到 GitHub Releases。
- **本地构建**（需要 Node.js、JDK 17 与 Android SDK）：

  ```bash
  # 本地调试包（无需 Keystore）
  ./mobile/scripts/setup-android.sh

  # 本地正式签名 Release APK（密钥请存放在仓库外，切勿提交到 Git）
  ANDROID_BUILD_TYPE=release \
  ANDROID_KEYSTORE_PATH="$HOME/.config/comiket-planner/android-release.jks" \
  ANDROID_KEY_ALIAS="comiket-planner" \
  ANDROID_KEYSTORE_PASSWORD="<store-pass>" \
  ANDROID_KEY_PASSWORD="<key-pass>" \
  ./mobile/scripts/setup-android.sh
  ```

  脚本依次执行：同步网页资源到 `mobile/www`（`scripts/sync_mobile_assets.py`，会剔除个人数据）→ 安装 Capacitor 依赖 → 生成/同步 Android 工程并挂载 `mobile/scripts/release-signing.gradle` → Gradle 打包（Release 或 Debug）→ Release 模式下执行 `apksigner` 签名与非 Debug 证书校验。

详细设计见 [specs/archive/m3-android-offline](../specs/archive/m3-android-offline/)。


## 7. iOS PWA 离线使用（M17 Phase 1）

iPhone 端不需要上架 App Store，直接用 Safari 把本服务「添加到主屏幕」即可离线使用（Phase 2 的 Capacitor TestFlight 打包不在本期范围）。

- **首次在线预热**：在 iPhone Safari 打开站点并登录后，页面顶部状态条会显示 `离线包已就绪（上次同步：MM-DD HH:mm）`。点击「📦 预热离线包」会通过 Service Worker 刷新应用壳、4 张官方矢量底图（`static/maps/*.svg`）、`/data/booth_cells_<EVENT>.json`、`/data/nav_graph_<EVENT>.json` 缓存，并更新 IndexedDB 里的个人清单快照。
- **添加到主屏幕**：仅 iOS Safari 且尚未处于独立全屏模式时，页面会显示可关闭的「Safari 分享 → 添加到主屏幕即可离线使用」提示；关闭后不再重复弹出。手机桌面的 `180×180` 图标来自 `static/icon-180.png`，Manifest 同时声明 `192×192` 与 `512×512` PNG（由 `static/icon.svg` 离线栅格化，均为不透明 RGB PNG）。
- **断网使用**：开启飞行模式后从主屏幕重开，应用壳、矢量地图与摊位格库/路网由 Service Worker 缓存提供；清单、已买状态和离线修改中的「已买」「备注」从按当前登录用户 ID 隔离的 IndexedDB 快照读取并写入待同步队列，路线由浏览器端同构 `router.js` 重算。页面会显示上次同步时间与待同步条数。
- **恢复联网**：`online` 事件或点击「立即同步」会按入队顺序逐条重放 `PATCH /api/booths/<id>`（只提交改动的字段），全部成功后刷新快照并清空队列；网络错误、5xx、会话过期（401）或限流（408/429）会保留队列稍后重试；404（展位已删除）、400（校验失败）等永久性 4xx 会移出该条并记入 IndexedDB `sync_failures`，状态条提示「有 N 条修改未能同步：展位已删除/校验失败」且继续处理后续条目。点击「退出登录」前若仍有未同步队列，会先尝试同步；同步不了会弹确认「还有 N 条离线修改未同步，退出会丢失，确定退出？」，确认后才清空当前用户的 IndexedDB 快照、待同步队列、失败记录与缓存登录资料，避免同设备换账号串数据。
- **缓存与安全边界**：`static/sw.js` 的缓存名带版本前缀 `cmk-static-v<version>`，升级静态资源时请递增 `CACHE_VERSION`，新 Service Worker 激活时会删除旧版缓存。`/api/*` 响应永不进入 Cache Storage（`/api/auth/*`、`/api/cloud/*` 严格 Network-Only；`/api/booths` 仅由应用校验用户 ID 后存入 IndexedDB）。`/data/` 只读路由仅放行 `event_config.json`、`booth_cells_*.json`、`nav_graph_*.json`、`nav_obstacles_*.json` 与 `booths.example.csv` 等公开文件，对 `booths.csv`、`comiket.db` 或任意其他路径一律返回 404。
- **HTTPS 要求**：Service Worker 仅在 HTTPS 或 `localhost`/`127.0.0.1` 下注册；部署到 Cloud Run 后默认满足。CSP 保持原有严格策略，未放宽。

## M28 发布与观测

发布时保留查询参数和 X-Cmk-Build，勿复用 CMK_BUILD_ID，前后版本 API 需兼容。先灰度检查安装失败率与离线重开；回滚切回上个完整镜像并核对 SW 更新，不清站点数据。客户端订阅 comiket:pwa-startup 或读取 ComiketStartup.snapshot()，仅聚合 stage/status/durationMs/build，分版本统计超时率、重试率与 interactive P95，禁止采集请求内容、地址或身份。HTML 前无 JS 事件，须结合入口请求与浏览器追踪。
