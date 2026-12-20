# 地图与界面

> 本文是 [架构总览](./README.md) 的分篇。新增或改动本领域的模块时，在这里补一段：写清模块文件、数据流，以及 Web 和离线端分别怎么做。

底图渲染、缩放、路线显示与回放、地图上的编辑入口，以及手机和桌面的布局。两端行为须一致，见 [宪章](../constitution.md) 第 6 条。

## 底图与视口
- **M1（移动端适配）与 M2（真矢量缩放）**：可并行开发；M1 专注布局/手势/底部抽屉/PWA，M2 专注 SVG 底图管线与 `viewBox` 渲染，两者在 `mapStageWrap` 交互层解耦对接。
- **视口**：`static/core/map_viewport.js` 直接改 `<svg viewBox>` 实现 1–12 倍无损平移缩放，不用 CSS `scale()`，任何缩放下线条和标记都按原生分辨率重绘。底图由 `scripts/fetch_maps.py` 从官方 B4 PDF 转成矢量 SVG。
- **M9（路线样式与回放）**：路线线宽按屏幕像素固定并加白色描边；`static/core/route_playback.js` 沿折线等距采样方向箭头，按恒定速度播放多馆路线，镜头经 `MapViewport` 平滑跟随，用户手动拖动时暂停跟随。

## 地图上的编辑
- **M15（以地图为主的编辑交互与点选添加）**：新增 `static/core/map_editor.js` 纯核心引擎（2×2% 空间网格索引、双级 LOD 合批 SVG 格线、`pan`/`add`/`select` 交互状态机、框选几何、平移惯性与路由调序辅助）及 `GET /api/booth-cells` 懒加载接口，与 M12 半格涂色、M1 移动端底部抽屉及 M18 粘贴识别无缝协同。
- **M30（摊位区域标记）**：`static/core/region_cells.js` 建立真实格键索引、手势历史与分组路径，`static/core/region_editor.js` 将选择、管理、预览接到 M15 视口和 M20 灰格之上，个人半格与路线仍在上层；样式在 `static/region_editor.css`。`static/core/region_store.js` 在现有 IndexedDB meta 按用户/届次/地图保存快照及待同步变更，`backend/regions.py` 在已认证会话中校验官方键、逐 ID 合并到 `map_regions`，版本和时间由服务端生成。SW 预缓存模块，断网时读取本机副本，回网重传。区域不进入个人清单、路网或寻路输入。
  - **区域修复**：Web 和离线端通过 `static/core/idb_store.js` 共享读写事务。`static/core/region_store.js` 在同一 IndexedDB 事务中合并不同标签页的修改，按修订确认同步结果，保留发送期间产生的新修改；`static/app.js` 在启动时按账号和届次重放各图待发队列，无需先打开原图；`static/core/region_editor.js` 的选格与加摊表单互斥。服务端仍按区域 ID 合并，离线和在线共用同一套区域键。

## 面板与布局
- **M42（桌面齐屏三区与双向联动）**：桌面端在 min-width: 1141px 下将页面锁定在 100dvh，顶部导航/KPI 固定，地图与清单面板填满剩余高度；M40 的 mapHeightSplit 仍负责地图与动线概览分配并保留本机偏好。右侧筛选区固定，listContainer 独立滚动，非动线编辑态省略空的 col-edit 列。地图 pin 与清单行共用 selectedBoothId：地图点选只滚动清单容器并居中脉冲高亮，清单行点选调用既有 focusBooth 聚焦地图；筛选隐藏时提供恢复入口。两侧 hover 只切换 is-hovered，不重排、不滚动、不修改后端数据。移动端继续沿用单栏、底部导航和正常滚动。
- 日程隔离补充：区域快照和待同步队列按用户、届次、具体日程和地图分键（`regions:<uid>:<event>:d<day>:<map_id>`）；后端 `map_regions` 主键包含 `day`，旧表/旧本机缓存迁移到第 1 日。`day=0` 仅作汇总视图，不加载或编辑任何日染色。
- **M39**：手机端 M24 分馆面板随固定出入口一起移除。底图切换和动线编辑仍独立可用。
- **M39**：手机和桌面共用 `static/index.html` 与 `static/app.js`，不再挂载 M27 门面板、选择器或门标。跨图展示转场，切图后仅绘制当地路径。
- **M40（桌面分栏与地图高度）**：超过 1140px 时，`static/core/panel_resizer.js` 将指针和键盘输入转换为 `static/panel_resizer.css` 的网格比例和画布高度。主页、编辑弹窗和画布的偏好分别存在本机 localStorage，双击删除对应项，不参与账户同步。编辑弹窗仍搬移原画布，MapViewport 监听尺寸并保留 viewBox。清单表头和表体共享滚动容器。SW 预缓存两个资源，Capacitor 复用 core 脚本路径重写及独立样式映射，窄屏沿用原布局。
- **M41（PDF 地图图层选项）**：`static/app.js` 在导出弹窗中复制当前地图工具栏的格网、动线、未选摊位和标签状态，并以临时的五项 `show_*` 参数提交；可选的 `comiket.ui.pdfExportLayers` 本机偏好只影响下次弹窗默认值，不反写主界面。`backend/pdf_exporter.py` 在官方 SVG 底图上按层绘制格网、M30 可见区域、未选半格、路线及 CJK 标签，区域查询通过 `PRAGMA table_info(map_regions)` 兼容带/不带 `day` 列，东/西/南四馆共用同一套 `cell_geometry` 坐标。
