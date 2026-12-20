# 场馆数据与摊位格

> 本文是 [架构总览](./README.md) 的分篇。新增或改动本领域的模块时，在这里补一段：写清模块文件、数据流，以及 Web 和离线端分别怎么做。

官方地图建模出的摊位格、半格几何、展位地址的解析与查重。所有位置以当届官方地图为唯一依据，见 [宪章](../constitution.md) 第 3 条。

## 摊位格库
- **M8（官方摊位格建模）**：`scripts/build_booth_cells.py` 从官方 PDF 提取每个摊位格的矩形、馆、区块、编号、朝向通道和类型（壁、シャッター、岛中、角），生成 `data/booth_cells_C109.json`；`scripts/verify_booth_cells.py` 校验格数、a/b 半格落点和抽样摊位。`backend/coords.py` / `static/core/coords.js` 改为查表，查不到时返回 `exact: false`，界面标为估算位置。换届次时只需换 PDF 重跑脚本。
- **M12（半格精确涂色）与摊位格几何**：`backend/cell_geometry.py` 与 `static/core/cell_geometry.js` 为 Python 与前端共享的同构半格几何计算模块，基于 M8 官方摊位格模型计算 `a` / `b` / `ab` 精确多边形与标注位置，同时服务 Web 地图叠加层与 PDF 导出。
- **M23（半格逆时针划分方向）**：岛摊按外圈逆时针编号，`backend/cell_geometry.py::island_half_cell_dir()` 统一给出顶/底端行竖切（a 右/左、b 左/右）与左右列中间行横切的 `dir`；`scripts/build_booth_cells.py` 据此重算 `data/booth_cells_C109.json`（东123/东7/西12 全量），地图涂色、M21 面板、路线终点与 PDF 导出均按新 `dir`/`a`/`b` 解析。壁摊、门摊沿墙面逆时针方向先 a 后 b。

## M32 · C109 四馆注册与校准

`scripts/fetch_maps.py` 与 `scripts/build_booth_cells.py` 分别从官方合册第 1–4 页生成去位图的 SVG 和格表，`data/event_config.json` 的 `maps` 按 `e123`、`e7`、`w12`、`s12` 注册。原图为 1031.81 × 728.504，几何按各图自身的百分比存储，不依赖显示画布。世界画布仅在展示时平移、缩放各原图，点选须逆变换回原图；不把世界坐标写回摊格或用画布比例推算米数。`backend/router.py` 与 `static/core/router.js` 仅在 s12 有路网及有效比例尺时规划南馆，否则返回 warnings，清单和原格不变。前三馆 4701 格复用既有校准的 `aisle_xy`；南馆 900 格的 57 个岛段按 M23 分席。

Web 读取配置和官方格库，离线端使用打包副本。`backend/coords.py` 和 `static/core/coords.js` 对同一格键查表，双端 `catalog_csv`、选位器和清单沿用相同的馆别与地址校验；标签与总览读取同一注册表。地图注册不代表路网或离线包已就绪，分别由 M33、M36 接入。

## 展位地址与查重
- **M21（展位选择、查重和回填）**：`static/core/booth_selector.js` 按当届 `booth_halls` 和 M8 格库校验展馆、区块、编号与席位，二级确认只返回地址。`static/app.js` 维护一级会话和地图视图快照，M15 点格、M18 粘贴与编辑共用预览；按会话、日期和请求次序丢弃迟到响应。`static/core/booth_form.js` 区分固定编辑与可撤销回填，生成带版本的差量更新。`static/core/booth_identity.js` 在 Web 与离线端按届次、参展日和整桌重叠关系筛选候选；`backend/booth_identity.py` 在服务端解析、校验地址与重叠。写入时由 `backend/db.py` 或 `static/core/data_provider.js` 在当前用户库的 SQLite 事务内重新检查版本和占用；未知席位不会推定为整桌。共享资源由 `scripts/sync_mobile_assets.py` 同步，不打包个人数据。
  - M21 前只有 C109。Web 与 Android 都在首次增加 `booths.event_code` 列时，给原有行补记当前届次，保留 ID、写入版本及手排顺序。已有该列的库不重复回填，不改写其他届次。加载清单和同步无需人工确认。新用户示例行不参与占用判定，真实同址新增与示例并存。

## 双端一致性
- `scripts/export_golden_vectors.py` 从 Python 的 `coords` 与 `router` 导出黄金向量，JS 侧测试逐项比对，保证 Web、离线端和服务端算出同样的坐标与路线。

M32 R1：`data/event_config.json` 经 `/api/config` 透传。仅 `maps.s12.route_optional_when_missing === true` 且同活动、同版本图确实缺该键时，M31 启动可略过此馆并显示 `route_unavailable_message`；不得改清单、伪造 ready 或跳过损坏图。真图存在时按正常校验，双端 router 按实际路网规划。
