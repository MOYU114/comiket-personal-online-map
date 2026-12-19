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

云盘同步的完整设计（Token 校验、拉取合并规则、旧版服务账号迁移等）见 [specs/archive/m6-google-auth-cloud-sync](../specs/archive/m6-google-auth-cloud-sync/)。

## 6. Android 离线 App

App 基于 Capacitor，把 `static/` 下的网页、矢量地图和前端寻路引擎打包进 APK，数据存放在手机本地 SQLite。

- **自动构建**：`.github/workflows/ci-release.yml` 的 `android-apk` Job 会构建 APK；推送版本标签时自动附到 GitHub Releases。
- **本地构建**（需要 Node.js、JDK 17 与 Android SDK）：

  ```bash
  ./mobile/scripts/setup-android.sh
  ```

  脚本依次执行：同步网页资源到 `mobile/www`（`scripts/sync_mobile_assets.py`，会剔除个人数据）→ 安装 Capacitor 依赖 → 生成/同步 Android 工程 → `./gradlew assembleDebug`。

详细设计见 [specs/archive/m3-android-offline](../specs/archive/m3-android-offline/)。
