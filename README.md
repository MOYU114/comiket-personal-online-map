# Comiket Planner 🗺️

一个**多用户数据隔离 / Python 走廊寻路引擎 / 前端展示层解耦**的 Comic Market（コミケ）参展清单、官方地图可视化与自动路径规划工具。

基于 **Python 3 标准库 + SQLite**（本地运行**零第三方依赖**），支持邮箱密码与 **Google 一键登录**，每位用户拥有完全独立的参展摊位表、自定义动线和个人 Google Sheets 同步配置，并支持从 X（Twitter）链接一键抓取解析摊位并落点东京国际展示场官方配置图。

---

## 核心特性

- **多用户 SQLite 独立存储（`data/comiket.db`）**：
  - 支持 **邮箱 + 密码注册登录**（PBKDF2-SHA256 强哈希 + HttpOnly Session Cookie）以及 **Google Sign-In**（`GOOGLE_OAUTH_CLIENT_ID`）。
  - 严格按 `user_id` 隔离每位用户的摊位、路线顺序与云盘同步配置，互不可见、互不干扰。
  - 支持随时 **导入 CSV（覆盖或合并）** 与 **导出个人 CSV**，无缝兼容 Excel / Apple Numbers。
- **官方场馆地图可视化（`static/maps/`）**：内置官方配置图（東1–3、東7、西1–2）与全场总览矢量图，支持滚轮缩放（最大 `6.5x`）、拖拽平移、**动线与图钉随缩放倍率自适应反向缩放**（高倍放大不遮挡桌号）以及一键显隐动线。
- **Python 实战热度感知 + 时间轴路径规划（`backend/router.py`）**：
  - 自动识别 **🚪 门摊（卷帘门）> 🧱 壁摊 > 📐 岛角（生日席）> 🏝️ 普通岛摊** 及 `ab` 双连摊（支持手动覆写），结合画师 **X 粉丝数、当届推文互动量与会场限定风险**计算综合热度分 `HeatScore`。
  - 支持 **早鸟票 (10:30) / 午前票 (11:00) / 午后票 (12:30)** 时间轴仿真，动态模拟 10:55 黄金切点、11:20 东/西馆拥挤与高峰期西→东跨馆惩罚，通过 **Dijkstra 走廊寻路 + 多起点 Or-opt / 2-opt** 求解最优个人单排路线。
  - 支持 4 种策略：`🔥 实战热度优先 (默认)`、`🎯 严格 S→A→B→C (层内按热度+壁摊)`、`📏 纯最短步行距离` 以及 **手动拖拽自定义顺序 (`custom`)**，并自动输出每站预计到达时间、排队分钟数与坐牢/跨馆/完售风险预警。
- **X (Twitter) 链接一键添加 / 热度刷新（`backend/x_fetcher.py`）**：
  - 粘贴任意推文或画师主页链接（`@handle` / `x.com/.../status/...`），Python 后端自动抓取正文、昵称、粉丝数、推文互动量与「お品書き」配图，并支持「🔄 刷新热度」批量补全存量画师数据。
  - 同账号同日程自动去重合并更新，方便后续画师放出最终菜单时一键追更。
- **Obsidian Markdown 一键同步导出（`backend/exporter.py`）**：支持网页导出或命令行导出带原生复选框 `- [ ]` 与路线序号的 Markdown 清单。
- **Docker + Google Cloud Run 托管 & GCS 持久化 + 个人 Google Sheets 同步（`backend/cloud_sync.py`）**：
  - **GCS SQLite 快照持久化**：配置 `GCS_BUCKET` 后，容器启动时自动从 GCS 拉取 `comiket.db`，任意数据变更后防抖自动备份快照回 GCS，解决 Cloud Run 无状态重启问题。
  - **每用户独立 Google Sheets 双向同步**：每位用户可在网页「☁️ 云盘同步」中绑定自己的 `Google Sheet ID`、工作表名与自动同步开关。

---

## 目录结构

```text
comiket-planner/
├── app.py                  # 启动入口（python3 app.py --open）
├── backend/
│   ├── config.py           # 读取 event_config.json、DB_PATH 与认证配置
│   ├── db.py               # SQLite 多用户持久化层（users / sessions / booths / user_settings）
│   ├── auth.py             # 邮箱密码与 Google ID Token 认证 + Session 管理
│   ├── cloud_sync.py       # GCS SQLite 快照持久化 + 每用户 Google Sheets 双向同步
│   ├── coords.py           # 东京国际展示场全馆摊位号 -> 地图坐标解析引擎
│   ├── router.py           # Dijkstra 走廊寻路 + 2-opt TSP 优先级路线规划
│   ├── x_fetcher.py        # 服务端 X 推文/主页抓取与日文 Comiket 信息提取
│   ├── exporter.py         # Obsidian Markdown 同步导出器（支持 CLI）
│   └── server.py           # 零依赖 REST API（Cookie 鉴权）+ 静态资源服务
├── data/
│   ├── booths.example.csv  # 新用户匿名示例模板
│   ├── comiket.db          # SQLite 数据库（已加入 .gitignore，不会上传到 GitHub）
│   └── event_config.json   # 届次日程、入口坐标、通道网格与跨馆耗时配置
├── static/
│   ├── index.html          # 前端页面（含登录/注册浮层与云盘配置弹窗）
│   ├── styles.css          # 样式与缩放自适应 SVG 变量
│   ├── app.js              # 前端交互层，所有运算与数据隔离走 /api/*
│   └── maps/               # 分离存放的官方展馆配置图 PNG
├── scripts/
│   └── fetch_maps.py       # 跨届复用脚本：一键拉取官方 B4 地图 PDF 并转 PNG
└── tests/
    └── test_planner.py     # 后端与多用户隔离单元测试
```

---

## 快速开始

需要 **Python 3.10+**，本地运行无需安装任何第三方依赖：

```bash
git clone https://github.com/MOYU114/comiket-personal-online-map.git
cd comiket-personal-online-map
python3 app.py --port 8780 --open
```

浏览器打开 `http://127.0.0.1:8780`，注册一个账号即可开始规划。

### 命令行导出 Obsidian Markdown

```bash
python3 -m backend.exporter --user you@example.com --mode strict --out ./C109_checklist.md
```

### 运行单元测试

```bash
python3 -m unittest discover -s tests -v
```

---

## Docker & Google Cloud Run 在线部署 + GCS 持久化

### 1. Docker Compose（VPS / NAS / 本地容器）

```bash
cp .env.example .env
# 可在 .env 中配置 GOOGLE_OAUTH_CLIENT_ID、OWNER_EMAIL、GCS_BUCKET 等
docker compose up -d --build
```

容器默认挂载 `./data:/app/data`，所有用户数据与摊位修改均持久化到宿主机 SQLite（`data/comiket.db`）。

### 2. Google Cloud Run 无服务器托管 + GCS SQLite 持久化（推荐）

Cloud Run 容器文件系统在缩容后会重置，只需创建一个私有 GCS Bucket 并配置 `GCS_BUCKET`，容器即可在**启动前自动拉取 `comiket.db`**，并在**每次数据变动后防抖同步快照回 GCS**（免静态密钥，直接使用 GCP Metadata Server）：

1. 在 GCP 创建私有存储桶（例如 `my-comiket-planner-db`），授予 Cloud Run Service Account 该存储桶的 **Storage Object Admin** 权限。
2. （可选）在 Google Cloud Console 创建 OAuth 2.0 Web Client ID，将 Cloud Run 域名加入 Authorized JavaScript origins，并设置 `GOOGLE_OAUTH_CLIENT_ID` 开启 **Google 一键登录**。
3. （可选）设置 `OWNER_EMAIL`（以及 `GOOGLE_SHEET_ID`），站长首次用该邮箱注册时会自动拉取自己的表格；其他访客则自动获得匿名示例清单。
4. 一键部署到东京节点（`asia-northeast1`，紧邻东京国际展示场）：
   ```bash
   GCS_BUCKET="my-comiket-planner-db" \
   OWNER_EMAIL="you@example.com" \
   GOOGLE_OAUTH_CLIENT_ID="xxx.apps.googleusercontent.com" \
   ALLOW_REGISTRATION=true \
   ./deploy/cloudrun.sh <你的_GCP_PROJECT_ID> asia-northeast1
   ```
5. 部署完成后，每位登录用户均可点击顶部 **「☁️ 云盘同步」** 绑定自己的 Google Sheet ID（将表格共享编辑权限给 Cloud Run Service Account 即可双向同步）。

---

## 复用到下一届 Comiket（如 C110 / C111）

1. **拉取新一届官方配置图**（需系统安装 `ghostscript`，可选 `pillow` 压缩体积）：
   ```bash
   python3 scripts/fetch_maps.py --event C110
   ```
2. 修改 `data/event_config.json` 中的 `event_code`、`event_name`、`days` 日期配置。
3. 通过网页顶部 **「📤 导入 CSV」** 导入新一届摊位表（留空 `x, y, ax, ay` 会由 Python 自动解析坐标）。

---

## REST API 概览

### 公开接口（无需登录）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/healthz`, `/api/health` | 健康检查与 GCS 持久化状态 |
| `GET` | `/api/config` | 获取届次配置、入口列表、优先级定义与登录能力配置 |
| `GET` | `/api/auth/me` | 查询当前登录态与用户信息 |
| `POST` | `/api/auth/register` | 邮箱注册并下发 HttpOnly Session Cookie |
| `POST` | `/api/auth/login` | 邮箱密码登录并下发 Session Cookie |
| `POST` | `/api/auth/google` | 验证 Google ID Token 登录或自动注册 |
| `POST` | `/api/auth/logout` | 注销当前 Session 并清除 Cookie |

### 个人数据接口（需登录 Cookie，按 `user_id` 严格隔离）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/booths` | 读取当前用户的全部摊位 |
| `POST` | `/api/booths` | 新增或按 `@handle + day` 合并更新摊位 |
| `PATCH` | `/api/booths/<id>` | 局部更新优先级、勾选、预算、已买状态或备忘 |
| `DELETE` | `/api/booths/<id>` | 删除当前用户的指定摊位 |
| `POST` | `/api/booths/batch` | 批量操作（`wall_to_s`、`clear_day`、`reset_order`） |
| `POST` | `/api/booths/import-csv` | 导入 CSV 文本（支持覆盖或合并） |
| `GET` | `/api/route` | 计算走廊贴合路径（参数：`day`, `entry`, `mode`） |
| `POST` | `/api/route/order` | 保存用户自定义路线顺序并返回重算后的路线 |
| `POST` | `/api/coords/resolve` | 解析展位号对应的展馆与官方图精确坐标 |
| `POST` | `/api/x/parse` | 服务端抓取 X URL 或从文本提取 Comiket 摊位信息 |
| `GET` | `/api/export/markdown` | 导出当前用户的 Obsidian Markdown 清单 |
| `GET` | `/api/export/csv` | 下载当前用户的 CSV 表格 |
| `GET` | `/api/cloud/status` | 获取 GCS 持久化状态与当前用户的 Google Sheets 配置 |
| `POST` | `/api/cloud/settings` | 保存当前用户的 Google Sheet ID / Tab / 自动同步设置 |
| `POST` | `/api/cloud/push` | 推送当前用户清单到个人 Google Sheet（并触发 GCS 快照） |
| `POST` | `/api/cloud/pull` | 从个人 Google Sheet 拉取覆盖当前用户清单 |

---

## 免责声明

- 展馆配置图版权归コミックマーケット準備会（Comic Market Committee）所有，本工具仅用于个人参展路线规划学习与整理。
- 开源协议：[MIT License](./LICENSE)
