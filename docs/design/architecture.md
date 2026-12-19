# 跨模块整体架构设计（PC Web / Mobile Web / Android Offline App）

## 1. 多端共享核心架构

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

## 2. 模块边界与依赖关系

- **M21（展位选择、查重和回填）**：`static/core/booth_selector.js` 按当届 `booth_halls` 和 M8 格库校验展馆、区块、编号与席位，二级确认只返回地址。`static/app.js` 维护一级会话和地图视图快照，M15 点格、M18 粘贴与编辑共用预览；按会话、日期和请求次序丢弃迟到响应。`static/core/booth_form.js` 区分固定编辑与可撤销回填，生成带版本的差量更新。`static/core/booth_identity.js` 在 Web 与离线端按届次、参展日和整桌重叠关系筛选候选；`backend/booth_identity.py` 在服务端解析、校验地址与重叠。写入时由 `backend/db.py` 或 `static/core/data_provider.js` 在当前用户库的 SQLite 事务内重新检查版本和占用；未知席位不会推定为整桌。共享资源由 `scripts/sync_mobile_assets.py` 同步，不打包个人数据。
  - M21 前只有 C109。Web 与 Android 都在首次增加 `booths.event_code` 列时，给原有行补记当前届次，保留 ID、写入版本及手排顺序。已有该列的库不重复回填，不改写其他届次。加载清单和同步无需人工确认。新用户示例行不参与占用判定，真实同址新增与示例并存。
- **M14（清单导入）**：`backend/catalog_csv.py` 与 `static/core/catalog_csv.js` 解析チェックリスト和通用表，按活动日期、M8 格库和用户配色生成预览。Web 确认后经 `backend/db.py` 合并或覆盖，离线 `static/core/data_provider.js` 写入 SQLite。原始文件不落盘，额外列只取 HTTP(S) 链接。空展位标记为 `pending` 并排除出路线。两端共用 `tests/fixtures/catalog_golden.csv`。
- **M12（半格精确涂色）与摊位格几何**：`backend/cell_geometry.py` 与 `static/core/cell_geometry.js` 为 Python 与前端共享的同构半格几何计算模块，基于 M8 官方摊位格模型计算 `a` / `b` / `ab` 精确多边形与标注位置，同时服务 Web 地图叠加层与 PDF 导出。
- **M11（高清矢量路线图 PDF 导出）**：`backend/pdf_exporter.py` 基于 PyMuPDF（`fitz`）与 `backend/cell_geometry.py`、`backend/router.py` 直接在官方底图 PDF 上叠加半格色块、编号徽标与路线折线，无需无头浏览器即可导出可打印的 Web Catalog 风格矢量 PDF。
- **X 链接与文本解析**：`static/core/x_parser.js`（与后端 `backend/x_fetcher.py` 规则对齐）在前端支持从 X 链接与手动粘贴文本中即时提取日程、展馆与展位号，用于离线与锁推兜底解析。
- **M18（粘贴识别）**：使用 `static/core/booth_text_parser.js` 在本地按行提取展位、日程、名称与链接。`backend/booth_text_parser.py` 使用同一套黄金样例，`x_parser.js` 与 `x_fetcher.py` 为旧入口保留兼容默认值。Web 通过 `GET /api/booth-cells` 加载当前届公开格库，离线端读取打包资源。预览复用 `coords.js` 与 `cell_geometry.js`，仅保存时向 `POST /api/booths` 提交确认后的表单字段，链接抓取需单独触发。

- **M17（iOS PWA 离线增强，Phase 1）**：面向 iPhone Safari「添加到主屏幕」的零费用离线方案（Phase 2 Capacitor TestFlight 打包本单不做）。`static/sw.js` 以 `cmk-static-v<version>` 版本化缓存缓存应用壳与 3 张官方矢量底图、`booth_cells_C109.json`、`nav_graph_C109.json` 与全部前端 JS/CSS，激活时清理旧版缓存；`/api/*` 一律不写入 Cache Storage（`/api/auth/*`、`/api/cloud/*`、`/api/booths` 等严格 Network-Only）。`static/core/idb_store.js` 负责按登录用户 ID 隔离的 IndexedDB 快照、`pendingOps` 写队列、永久 4xx 同步失败记录（`sync_failures`，DB v2）与登出清库；`static/core/data_provider.js` 的 Web Provider 在断网时读取快照、把局部 `PATCH`（已买/备注等）按序入队并复用同构 `router.js` 重算路线，恢复联网后按序重放并刷新快照；遇网络/5xx/401/408/429 保留队列稍后重试，遇 404/400 等永久 4xx 记录原因并继续重放后续条目。`static/core/idb_offline_ui.js` 注册 Service Worker、展示上次同步时间/待同步数/未同步修改数及原因、提供「预热离线包」「立即同步」与登出前先同步/未同步确认、仅 iOS Safari 非独立模式可见的可关闭「添加到主屏幕」提示；样式位于 `static/offline.css`。`backend/server.py` 仅对白名单公开数据文件开放只读 `/data/<file>`（供 Service Worker 缓存），并为 `/sw.js` 设置 `Service-Worker-Allowed: /` 与 `no-cache`，不改动 CSP。
- **M0（治理与门禁）**：所有后续模块的前置底座，定义 `AGENTS.md`、Spec 目录规范、`agent_guard.py` 与 CI 流水线。
- **M1（移动端适配）与 M2（真矢量缩放）**：可并行开发；M1 专注布局/手势/底部抽屉/PWA，M2 专注 SVG 底图管线与 `viewBox` 渲染，两者在 `mapStageWrap` 交互层解耦对接。
- **M3（Android 离线端）**：依赖 M1 + M2 完成后的移动端矢量体验，引入同构 JS 寻路引擎、`DataProvider` 适配层与 Capacitor Android 工程 + GitHub Actions APK 自动打包。
- **M16（热度设置）**：`backend/router.py` 与 `static/core/router.js` 在单个用户的清单内按天计算缺失项的估算值，样本不足时扩大到该用户全部天数。服务端从 `user_settings.planner_weights` 读取参数，离线端从本地 SQLite 读取。预览只计算路线，保存后调序和导出共用设置。手动分与档位随清单同步，个人权重不写入共享表格。
- **M4（GPS 定位与保底路线跟随）**：基于 M2 的地图坐标空间与 M3 的 Android 定位能力，提供自由开关、Big Sight 坐标校准与蓝点跟随（不破坏既有路线）。
- **M5（实时动态路径重算）**：建立在 M4 实时位置与现有热度/时间路由模型之上，以实验性双模式开关形式提供非破坏性重算建议。
- **M20（动线编辑，第 1～2 期）**：`static/core/route_editor.js` 管理可撤销的内存草稿、请求序号和显示偏移，`static/core/route_editor_ui.js` 连接动线列表、地图卡片、切日保护与全局偏好。地图和动线列表可以显示 `ui.routeDraft`，GPS、回放、导出和同步不消费草稿。M5 临时建议不能拆锁，M16 保存权重不重排确认版。
  - `backend/route_plan.py` 与 `static/core/route_plan.js` 重建当天目标、核对版本及有向锁，对调用方只接受 ID。M13 寻路器提供接入边、经过顶点、原始路径及展示折线；重新计算与已存走法不一致时标为失效而非静默覆盖。`backend/route_groups.py` 与 `static/core/route_groups.js` 以未选站、已买站、部分命中链为边界，把完整链作为整体比较，复用热度成本与路网距离缓存并重新仿真时间线。
  - Web 的 `route_plans(user_id,event,day)` 和独立 `route_preferences(user_id)` 与 `booths.route_order` 在同一 SQLite 事务更新。离线的展位和动线共用 `static/core/data_provider.js` 的连接与按库串行的写队列，由 `static/core/route_native.js` 在 Capacitor 下接入本地清单与打包路网。`sync_meta` 按届次/日期存计划，独立键保存全局偏好，在同一事务内复核、确认和推进同步版本。旧表不承载完整方案；外部清单覆盖后按已确认 ID 顺序投影，新站追加，缺失的锁端点等待显式解锁。
  - M21 与 M20 使用相同的届次边界和记录版本。未归属记录不参与当日动线；调整站序时刷新记录版本，移动展位时核对锁定端点。页面在编辑动线与选图改位之间互斥，按日期和请求序号丢弃迟到的预览。
- **M13（官方通道导航图与零穿墙路径规划）**：由 `scripts/build_nav_graph.py` 结合 `data/booth_cells_C109.json` 与 `data/nav_obstacles_C109.json` 生成 `data/nav_graph_C109.json`（并由 `scripts/verify_nav_graph.py` 生成叠图自检），`backend/router.py` 与 `static/core/router.js` 同构执行朝向感知无碰撞边挂载与 Dijkstra 寻路，并经 `GET /api/nav-graph` 与 `scripts/sync_mobile_assets.py` 同步至 Web 与 Android 离线端。
- **M15（以地图为主的编辑交互与点选添加）**：新增 `static/core/map_editor.js` 纯核心引擎（2×2% 空间网格索引、双级 LOD 合批 SVG 格线、`pan`/`add`/`select` 交互状态机、框选几何、平移惯性与路由调序辅助）及 `GET /api/booth-cells` 懒加载接口，与 M12 半格涂色、M1 移动端底部抽屉及 M18 粘贴识别无缝协同。
