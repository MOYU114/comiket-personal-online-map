# 架构总览

本目录记录**怎么做**：系统分层、模块边界和各模块的设计。**为什么这么做**以及不能违背的产品原则，在 [docs/constitution.md](../constitution.md)；研发流程在 [AGENTS.md](../../AGENTS.md)；单个功能的需求和测试记录在 `specs/` 与 `specs/archive/`。

## 分篇

| 文件 | 内容 | 主要模块 |
| :--- | :--- | :--- |
| [route-planning.md](./route-planning.md) | 路网与寻路、规划权重、动线编辑与确认、途经点、通行规则、导出、会场导航 | M4 M5 M11 M13 M16 M20 M22 M26 M29 |
| [map-ui.md](./map-ui.md) | 底图与视口、路线样式与回放、地图编辑、区域标记、面板布局 | M1 M2 M9 M15 M24 M27 M30 |
| [booth-data.md](./booth-data.md) | 官方摊位格库、半格几何、展位地址与查重、双端一致性 | M8 M12 M21 M23 |
| [import.md](./import.md) | 粘贴识别、カタログ CSV、Web カタログ 粘贴、AI 调研 Skill | M10 M14 M18 M19 M25 |
| [offline-sync.md](./offline-sync.md) | Android 离线端、PWA 离线、启动可靠性、账号与云端同步 | M3 M6 M17 M28 M31 M36 |
| [venue-entrances.md](./venue-entrances.md) | 入口、出口与馆间转场（**已取消**，M39 移除） | fix-hall-entrances、venue-followups、M27 |

新增模块时，在对应分篇加一段，写清文件、数据流和双端做法；跨领域的改动，在本页「模块边界」补一句。合入脚本的文档门禁会检查新增的 `backend/*.py`、`static/core/*.js`、`scripts/*.py` 是否在本目录任一文件中出现。

## 多端共享核心

```mermaid
flowchart TB
    subgraph SharedCore["共享核心层（单仓库单一真源）"]
        UI["响应式 UI + 底部抽屉 + 手势引擎\n(static/index.html · styles.css · app.js)"]
        VecMap["真矢量地图引擎\n(官方 PDF→SVG + 原生 SVG viewBox 缩放)"]
        CoreEngine["同构业务核心（Python + JS 对齐测试向量）\n坐标解析 coords · 走廊 Dijkstra + 热度路由 router · 校准 Homography"]
        Adapter["统一 DataProvider 抽象接口"]
    end

    subgraph WebRuntime["PC / 手机 Web 端 (Cloud Run)"]
        WebProv["WebApiProvider (REST + HttpOnly Cookie)"]
        PyBackend["Python ThreadingHTTPServer + SQLite + GCS + Per-User Sheets"]
    end

    subgraph AndroidRuntime["Android 离线 App 端 (Capacitor APK)"]
        AndProv["AndroidSqliteProvider (@capacitor-community/sqlite)"]
        LocalIO["本地 CSV/JSON 导入导出 + 联网按需云端双向同步"]
        GPS["Android 原生 GPS + 罗盘朝向 + Big Sight 单应性校准"]
    end

    UI --> VecMap
    UI --> CoreEngine
    UI --> Adapter
    Adapter --> WebProv --> PyBackend
    Adapter --> AndProv
    AndProv --> LocalIO
    UI --> GPS
```

## 共同约定

- **一份代码，三种运行环境**：PC 浏览器、手机浏览器（PWA）和 Android 离线 App 共用 `static/` 下的界面与 `static/core/` 业务模块，数据经 `static/core/data_provider.js` 的统一接口读写：Web 走 REST，离线端走本机 SQLite / IndexedDB。
- **Python 与 JS 同构**：坐标、半格几何、寻路、规划、解析等核心逻辑在 `backend/` 和 `static/core/` 各有一份，由同一组黄金样例保证结果一致（见 [booth-data.md](./booth-data.md#双端一致性)）。
- **官方数据为唯一真源**：摊位格、路网都由脚本从官方地图生成后入库（`data/*_C109.json`），运行时不现算、不手调。
- **个人数据按用户隔离**：服务端按 `user_id`，离线端按登录用户分库；公开数据（格库、路网、配置）可以缓存，个人数据和 `/api/*` 不进 Service Worker 缓存。

## 模块边界

- **M0（治理与门禁）**：所有模块的前置底座，定义 `AGENTS.md`、Spec 目录规范、`scripts/agent_guard.py` 与 CI。评审截图工具 `scripts/review_screenshots.py`（入口 `agent_guard.py screenshot`）只用于开发和评审，不随生产部署启用。
- **分层**：地图层（M1、M2、M9、M15）提供坐标空间和交互，数据层（M8、M12、M21、M23）提供摊位格与地址，路线层（M13、M16、M20、M22、M26、M29）在两者之上计算和编辑站序。导入只产出待确认的摊位，同步只搬运用户数据，两者都不改路线算法。
- **M36 本机恢复** 由离线层按会话选取确认计划和草稿，路线层复核站序与手绘意图。区域、清单待同步记录和本机草稿使用独立存储。
- **编辑互斥**：加摊/改位（M15、M21）、动线编辑（M20、M29）、区域标记（M30）、选门同一时间只能有一个处于编辑中。
- **依赖顺序**：M3 依赖 M1 + M2；M4 依赖 M2 的坐标空间和 M3 的定位能力；M5 建立在 M4 和路线模型之上。
