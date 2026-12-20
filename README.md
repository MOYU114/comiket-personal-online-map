# Comiket Planner 🗺️

[![Release](https://img.shields.io/badge/release-v1.0.0-2563eb.svg)](https://github.com/MOYU114/comiket-personal-online-map/releases)
[![GitHub stars](https://img.shields.io/github/stars/MOYU114/comiket-personal-online-map?style=social)](https://github.com/MOYU114/comiket-personal-online-map/stargazers)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)

**开源自部署的 Comic Market（コミケ）个人参展清单、四馆矢量地图与动线规划工具。**

把想去的同人摊位记下来，在东京国际展示场 **東1–3 / 東7 / 西1–2 / 南1–2** 四馆官方矢量底图上做 `a / b / ab` 半格涂色、按日分区染色、拖拽定制走法，并导出 Web Catalog 风格的高清矢量 PDF。手机离线也能用，会场没信号也不慌。

> 本项目为**个人开源自部署工具**（不提供公共托管站点），按下方 3 行命令即可在自己电脑或自有服务器上启动。如果帮到了你，欢迎点个 ⭐ Star！

![Comiket Planner v1.0.0 桌面端主界面](./docs/images/v1.0/01-main-workspace.png)

---

## 核心特色速览

完整图文操作步骤与效果截图，请看 👉 **[功能图解与用户手册（docs/user-guide.md）](./docs/user-guide.md)**。

| 分类 | 核心能力 | 详细图文 |
| :--- | :--- | :--- |
| **🗺️ 看图与标注** | 内置 **東1–3、東7、西1–2、南1–2** 四馆矢量底图与同人四馆总览；按 `a / b / ab` 精确半格涂色；支持**按日程独立**自定义颜色分区；桌面三区齐屏、面板可拖拽调宽、地图与清单**双向同步高亮**。 | [一、看图与标注](./docs/user-guide.md#一-看图半格标注与按日分区) |
| **➕ 查找、添加与导入** | 支持在地图上直接点击展位添加、粘贴 X（Twitter）推文原文自动识别展位号与日期；支持多文件/文件夹批量导入 **Web カタログ 收藏清单 CSV**、通用表格与 **AI 调研 Skill** 标准产出。 | [二、查找与导入](./docs/user-guide.md#二-查找添加与批量导入) |
| **👣 动线编辑与规划** | **用户路线优先**：打开、刷新、切日始终忠实保留你的站序；支持全屏工作台拖拽调整走法、添加途经点（可设停留时长）、锁定路段、自定义起终点；提供**按热度排序 / 实战热度优先 / 严格 S→A→B→C / 最短步行**四种策略一键重排与路线动画演示。 | [三、动线编辑](./docs/user-guide.md#三-路线规划与动线编辑) |
| **📄 导出与同步** | 支持勾选图层（摊位格 / 自定义颜色分区 / 动线 / 未选摊位 / 文字标签）导出 **Web Catalog 风格高清矢量 PDF**；支持导出 **Obsidian Markdown** 与本地 CSV；自行配置 Google OAuth 后可同步到本人 Google 表格。 | [四、导出与同步](./docs/user-guide.md#四-导出与跨设备同步) |
| **📱 移动端与离线** | 手机浏览器自动切换「地图 / 动线 / 清单」底部三标签，支持 **iOS PWA 离线预热**（断网看图、打卡、离线重排，联网自动同步）与 **Android 离线 APK**，内置 GPS 定位参考。 | [五、手机与离线](./docs/user-guide.md#五-手机端与会场离线使用) |

---

## 快速安装与本地部署

### 方式一：本地 Python 一键启动（推荐，零依赖上手）

环境要求：**Python 3.10+**。

```bash
git clone https://github.com/MOYU114/comiket-personal-online-map.git
cd comiket-personal-online-map
python3 app.py --port 8780 --open
```

浏览器会自动打开 `http://127.0.0.1:8780`，注册本地账号即可使用，数据保存在本地 `data/comiket.db`（SQLite）。

如需启用 **「📄 导出高清路线图 PDF」**（或自行配置 Google 表格同步），再安装可选依赖：

```bash
pip install -r requirements-cloud.txt
```

### 方式二：Docker Compose 自托管（本机 / NAS / 自有服务器）

```bash
cp .env.example .env
docker compose up -d --build
```

容器默认把 `./data` 挂载到 `/app/data`，所有清单、区域与动线数据均保存在你自己的宿主机目录中。

> 更多进阶自部署说明（环境变量、自建服务器开启 Google 登录与本人云盘同步、自行打包 Android APK、iOS PWA 离线说明），请见 **[部署指南](./docs/deployment.md)**。

---

## 文档导航

| 文档 | 内容 |
| :--- | :--- |
| **[功能图解与用户手册](./docs/user-guide.md)** | 5 大核心模块图文说明与真机效果截图（推荐先看） |
| **[部署指南](./docs/deployment.md)** | 本地运行、Docker、环境变量、Google 云盘自配置、Android/iOS 离线 |
| **[开发者指南](./docs/development.md)** | 目录结构、双环境测试、走廊路网与换届更新地图方法 |
| **[接口文档](./docs/api.md)** | 后端 REST API 列表 |
| **[产品宪章](./docs/constitution.md)** | 核心产品原则与已定决策 |
| **[架构设计](./docs/architecture/README.md)** | 网页端、移动端、路网与存储分篇架构 |

---

## 常见问题

**Q：需要连外部服务器吗？我的清单数据存在哪里？**
不需要。默认全部运行在你本机，数据只保存在本地 SQLite（`data/comiket.db`）；每个注册账号的数据彼此隔离，随时可以导出 CSV 或 PDF 备份。

**Q：为什么 PDF 导出提示缺少依赖？**
核心网页版零第三方依赖即可启动；导出高清矢量 PDF 依赖 PyMuPDF，执行 `pip install -r requirements-cloud.txt`（或使用 Docker 镜像）即可开启。

**Q：预计到达时间和排队时间准吗？**
依据摊位类型（门摊 / 壁摊 / 岛摊）、热度档位与入场票种估算，供规划参考，现场请以实际队列与工作人员指引为准。

---

## 免责声明

- 会场配置图版权归コミックマーケット準備会（Comic Market Committee）所有，本工具仅用于个人参展路线规划与非商业交流。
- 本项目为个人开源项目，与 Comic Market 官方无关。
- 开源协议：[MIT License](./LICENSE)（注：可选依赖 PyMuPDF 采用 GNU AGPL-3.0 协议，详见 [部署指南](./docs/deployment.md)）。
