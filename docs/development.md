# 开发者指南

本文面向想参与开发或了解实现细节的人。普通使用说明见 [README](../README.md)，部署方式见 [部署指南](./deployment.md)。

## 1. 技术概览

- **后端**：Python 3 标准库 + SQLite，本地运行零第三方依赖。`backend/server.py` 同时提供 REST API（见 [接口文档](./api.md)）与静态资源。
- **多用户隔离**：邮箱密码（PBKDF2-SHA256 哈希 + HttpOnly Session Cookie）与 Google 登录；摊位、路线顺序与云盘配置都按 `user_id` 隔离。
- **地图**：官方 B4 配置图转换成纯矢量 SVG（`static/maps/`），`static/core/map_viewport.js` 负责缩放平移，动线与图钉随缩放倍率反向缩放，高倍放大时不遮挡桌号。
- **摊位坐标**：`scripts/build_booth_cells.py` 从官方矢量 PDF 中提取每个摊位格（含 a/b 半格、朝向通道、摊位类型），生成 `data/booth_cells_C109.json`；`backend/coords.py` 与前端 `static/core/coords.js` 据此把展位号解析为地图坐标。
- **路线规划**（`backend/router.py`，前端同构实现 `static/core/router.js`）：
  - 自动识别摊位类型：门摊（卷帘门）> 壁摊 > 岛角（生日席）> 普通岛摊，以及 `ab` 双连摊（可手动覆写）；结合画师 X 粉丝数、当届推文互动量与会场限定风险计算热度分 `HeatScore`。
  - 按票种（早鸟 10:30 / 午前 11:00 / 午后 12:30）做时间轴仿真，模拟 10:55 黄金切点、11:20 东西馆拥挤和高峰期西→东跨馆惩罚。
  - 使用 Dijkstra 走廊寻路 + 多起点 Or-opt / 2-opt 求解单人路线，输出每站预计到达时间、排队分钟数与跨馆 / 完售风险。
  - 4 种策略：`smart`（实战热度优先）、`strict`（严格 S→A→B→C）、`shortest`（纯最短距离）、`custom`（手动排序）。
- **X 链接解析**（`backend/x_fetcher.py`）：服务端抓取推文正文、昵称、粉丝数、互动量与お品書き配图，从日文文本中提取 Comiket 摊位信息。
- **云盘同步**（`backend/cloud_sync.py`）：Google 用户以本人 `drive.file` 授权直连个人 Google Sheets；Cloud Run 上用 GCS 快照持久化 SQLite。
- **手机端**：`static/mobile.js` / `mobile.css` 提供手机布局；`mobile/` 是 Capacitor Android 工程，离线时通过 `static/core/data_provider.js` 读写本地 SQLite。
- **现场功能**：GPS 定位与地图校准（`static/gps_nav.js`、`static/core/geo_calibration.js`），实时重算（`static/core/realtime_reroute.js`），路线回放（`static/core/route_playback.js`）。

整体架构见 [docs/architecture/](./architecture/README.md)，产品原则见 [docs/constitution.md](./constitution.md)。

## 2. 目录结构

```text
comiket-planner/
├── app.py                    # 启动入口（python3 app.py --open）
├── backend/
│   ├── config.py             # 读取 event_config.json、DB_PATH 与认证配置
│   ├── db.py                 # SQLite 多用户持久化层
│   ├── auth.py               # 邮箱密码与 Google 登录 + Session 管理
│   ├── cloud_sync.py         # GCS 快照持久化 + 本人 Google Sheets 同步
│   ├── coords.py             # 展位号 → 地图坐标解析
│   ├── router.py             # 走廊寻路与路线规划
│   ├── x_fetcher.py          # X 推文 / 主页抓取与解析
│   ├── exporter.py           # Obsidian Markdown 导出（支持命令行）
│   ├── storage.py            # 旧版 CSV 存储兼容层（已弃用）
│   └── server.py             # REST API + 静态资源服务
├── data/
│   ├── booths.example.csv    # 新用户示例模板
│   ├── booth_cells_C109.json # 官方摊位格数据
│   └── event_config.json     # 届次日程、入口坐标、通道网格与跨馆耗时配置
├── static/
│   ├── index.html / app.js / styles.css   # 网页主界面
│   ├── mobile.js / mobile.css             # 手机布局
│   ├── gps_nav.* / realtime_reroute*      # GPS 与实时重算
│   ├── core/                              # 前后端同构的地图、坐标、寻路、数据层
│   └── maps/                              # 矢量配置图 SVG
├── mobile/                   # Capacitor Android 工程与构建脚本
├── scripts/                  # 地图转换、摊位格提取、移动端资源同步、门禁脚本
├── deploy/cloudrun.sh        # Cloud Run 一键部署
├── specs/                    # 每个功能的需求 / 设计 / 路线图 / 测试文档
├── docs/                     # 本文档、架构与评审记录
└── tests/                    # 单元测试
```

## 3. 本地开发与测试

```bash
python3 app.py --port 8780 --open          # 启动
python3 -m unittest discover -s tests -v   # 运行全部测试（部分测试需要 node）
```

命令行导出 Obsidian Markdown：

```bash
python3 -m backend.exporter --user you@example.com --mode strict --ticket early --out ./checklist.md
```

## 4. 换届更新（如 C110 / C111）

1. 转换新一届官方配置图为 SVG（需要 PyMuPDF）：

   ```bash
   python3 scripts/fetch_maps.py --event C110
   ```

2. 提取新一届摊位格数据：

   ```bash
   python3 scripts/build_booth_cells.py --event C110 --out data/booth_cells_C110.json
   ```

3. 修改 `data/event_config.json` 中的 `event_code`、`event_name`、`days` 等配置。
4. 在网页上通过「📤 导入 CSV」导入新一届摊位表（`x, y, ax, ay` 留空会自动解析坐标）。

## 5. 参与贡献

本仓库按 Spec 驱动开发：每个功能先在 `specs/<feature>/` 写需求、设计、路线图和测试文档，再从 `main` 切分支开发，合入 `test/integration` 并经过评审后才进入 `main`。完整流程与红线见 [AGENTS.md](../AGENTS.md)，评审记录在 [docs/reviews/](./reviews/)。

安全红线摘要：不要提交 `.env`、`data/booths.csv`、`data/*.db*`、`*.sa.json`、`credentials*.json`；前端动态文本一律经过 `escapeHtml()`；外链只允许 `http:` / `https:`。
