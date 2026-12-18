# Comiket Planner 🗺️

一个**数据 / Python 计算引擎 / 前端展示层完全解耦**的 Comic Market（コミケ）参展清单、官方地图可视化与自动路径规划工具。

纯 Python 3 标准库驱动（**零第三方依赖**），所有参展画师数据以标准 CSV 表格存储，支持从 X（Twitter）链接一键抓取解析摊位并自动落点东京国际展示场官方配置图。

---

## 核心特性

- **表格化数据存储（`data/booths.csv`）**：采用 UTF-8 BOM 编码，可直接用 Excel / Apple Numbers / VS Code 编辑，网页端每一次优先级切换、勾选、已买标记或新增摊位都会实时写回 CSV。
- **官方场馆地图可视化（`static/maps/`）**：内置官方配置图（東1–3、東7、西1–2）与全场总览矢量图，支持滚轮缩放（最大 `6.5x`）、拖拽平移、**动线与图钉随缩放倍率自适应反向缩放**（高倍放大不遮挡桌号）以及一键显隐动线。
- **Python 走廊级自动路径规划（`backend/router.py`）**：
  - 按当日场馆入口出发，基于真实主通道与岛间通道网格运行 **Dijkstra 最短路 + 最近邻 + 2-opt TSP** 优化，路线贴合真实走廊不穿墙。
  - 支持 3 种策略：`严格优先级 (S→A→B→C)`、`智能顺路 (优先级+45m内顺手扫隔壁)`、`最短步行距离`。
  - 自动计算馆内步行米数、跨馆移动通道与预估耗时，支持动画演示逛展动线。
- **X (Twitter) 链接一键添加 / 更新（`backend/x_fetcher.py`）**：
  - 粘贴任意推文或画师主页链接（`@handle` / `x.com/.../status/...`），Python 后端自动抓取正文、昵称与「お品書き」配图，自动识别日程、展位号、壁摊、R18、社团名与价格，并通过 `backend/coords.py` 自动匹配全馆精确坐标。
  - 同账号同日程自动去重合并更新，方便后续画师放出最终菜单时一键追更。
- **Obsidian Markdown 一键同步导出（`backend/exporter.py`）**：支持网页导出或命令行导出带原生复选框 `- [ ]` 与路线序号的 Markdown 清单。
- **Docker + Google Cloud Run 托管 & 云盘双向同步（`backend/cloud_sync.py`）**：
  - 开箱即用的 `Dockerfile`、`docker-compose.yml`、`cloudbuild.yaml` 与 `deploy/cloudrun.sh`（默认东京区域 `asia-northeast1`）。
  - 支持将 `data/booths.csv` 双向同步至 **Google Drive** 或在线 **Google Sheets**，在 Cloud Run 上可直接利用 GCP Metadata Server **免静态密钥自动认证**，启动拉取、每次修改自动推云盘。
  - 支持 `APP_PASSWORD` 环境变量一键开启 HTTP Basic Auth 密码保护。

---

## 目录结构

```text
comiket-planner/
├── app.py                  # 启动入口（python3 app.py --open）
├── backend/
│   ├── config.py           # 读取 event_config.json 与优先级配置
│   ├── coords.py           # 东京国际展示场全馆摊位号 -> 地图坐标解析引擎
│   ├── storage.py          # data/booths.csv 线程安全读写层（缺坐标自动补齐）
│   ├── router.py           # Dijkstra 走廊寻路 + 2-opt TSP 优先级路线规划
│   ├── x_fetcher.py        # 服务端 X 推文/主页抓取与日文 Comiket 信息提取
│   ├── exporter.py         # Obsidian Markdown 同步导出器（支持 CLI）
│   └── server.py           # 零依赖 REST API + 静态资源服务
├── data/
│   ├── booths.example.csv  # 匿名示例模板（首次启动若无 booths.csv 会自动复制生成）
│   ├── booths.csv          # 个人参展表（已加入 .gitignore，不会上传到 GitHub）
│   └── event_config.json   # 届次日程、入口坐标、通道网格与跨馆耗时配置
├── static/
│   ├── index.html          # 纯展示层 HTML（不含业务数据与寻路算法）
│   ├── styles.css          # 样式与缩放自适应 SVG 变量
│   ├── app.js              # 轻量前端交互层，所有运算走 /api/*
│   └── maps/               # 分离存放的官方展馆配置图 PNG
├── scripts/
│   └── fetch_maps.py       # 跨届复用脚本：一键拉取官方 B4 地图 PDF 并转 PNG
└── tests/
    └── test_planner.py     # 后端单元测试
```

---

## 快速开始

需要 **Python 3.10+**，无需安装任何第三方依赖：

```bash
git clone https://github.com/MOYU114/comiket-personal-online-map.git
cd comiket-personal-online-map
python3 app.py --port 8780 --open
```

浏览器打开 `http://127.0.0.1:8780` 即可使用。

### 命令行导出 Obsidian Markdown

```bash
python3 -m backend.exporter --mode strict --out ./C109_checklist.md
```

### 运行单元测试

```bash
python3 -m unittest discover -s tests -v
```

---

## Docker & Google Cloud Run 在线部署 + 云盘同步

### 1. Docker Compose（VPS / NAS / 本地容器）

```bash
cp .env.example .env
# 可在 .env 中设置 APP_PASSWORD（在线访问密码）与 Google Drive / Sheets ID
docker compose up -d --build
```

容器默认挂载 `./data:/app/data`，所有网页勾选改动都会直接持久化到宿主机 CSV。

### 2. Google Cloud Run 无服务器托管 + Google Drive / Sheets 自动同步（推荐）

Cloud Run 容器文件系统在缩容后会重置，开启 `AUTO_SYNC_CLOUD=true` 后容器会在**启动时自动从云盘拉取最新表格**，且**每次勾选/新增自动推送回云盘**：

1. 在你的 Google 云盘新建一个 `booths.csv`（或新建一个 Google Sheets 表格并建名为 `booths` 的工作表），记下 URL 中的 `FILE_ID` 或 `SHEET_ID`。
2. 在 Google Cloud 项目中启用 **Cloud Run API**、**Google Drive API** 和 **Google Sheets API**，把上述云盘文件/表格「共享 → 编辑者」授权给你的 Cloud Run 服务账号邮箱（免静态 JSON 密钥！）。
3. 一键部署到东京节点（`asia-northeast1`，紧邻东京国际展示场）：
   ```bash
   APP_PASSWORD="你的访问密码" \
   GOOGLE_SHEET_ID="你的_GOOGLE_SHEET_ID" \
   GOOGLE_DRIVE_FILE_ID="你的_DRIVE_CSV_FILE_ID" \
   AUTO_SYNC_CLOUD=true \
   ./deploy/cloudrun.sh <你的_GCP_PROJECT_ID> asia-northeast1
   ```
4. 部署完成后即可在手机/电脑浏览器随时访问 HTTPS 链接，也可以点顶部 **「☁️ 云盘同步」** 手动推送或拉取你在 Google Sheets 里改过的表格！

---

## 复用到下一届 Comiket（如 C110 / C111）

1. **拉取新一届官方配置图**（需系统安装 `ghostscript`，可选 `pillow` 压缩体积）：
   ```bash
   python3 scripts/fetch_maps.py --event C110
   ```
2. 修改 `data/event_config.json` 中的 `event_code`、`event_name`、`days` 日期配置。
3. 复制 `data/booths.example.csv` 覆盖 `data/booths.csv`（或直接用 Excel 填入 `day`、`artist`、`booth` 等列，留空 `x, y, ax, ay` 即可由 Python 自动解析坐标）。

---

## REST API 概览

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/config` | 获取届次配置、入口列表与优先级定义 |
| `GET` | `/api/booths` | 从 `data/booths.csv` 读取最新摊位表 |
| `POST` | `/api/booths` | 新增或按 `@handle + day` 合并更新摊位并写回 CSV |
| `PATCH` | `/api/booths/<id>` | 局部更新优先级、勾选、预算、已买状态或备忘 |
| `DELETE` | `/api/booths/<id>` | 从 CSV 删除指定摊位 |
| `POST` | `/api/booths/batch` | 批量操作（如 `wall_to_s`、`clear_day`） |
| `GET` | `/api/route` | 计算走廊贴合路径（参数：`day`, `entry`, `mode`） |
| `POST` | `/api/coords/resolve` | 解析展位号对应的展馆与官方图精确坐标 |
| `POST` | `/api/x/parse` | 服务端抓取 X URL 或从文本提取 Comiket 摊位信息 |
| `GET` | `/api/export/markdown` | 导出同步后的 Obsidian Markdown |
| `GET` | `/api/export/csv` | 下载当前 `data/booths.csv` |

---

## 免责声明

- 展馆配置图版权归コミックマーケット準備会（Comic Market Committee）所有，本工具仅用于个人参展路线规划学习与整理。
- 开源协议：[MIT License](./LICENSE)
