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
- **M24（手机端分馆面板折叠）**：在 `hallPanel` 内用原生按钮和 `aria-expanded` 折叠，只在 768px 以下生效；展开状态仅当前页面保留，选点或草稿时优先展开。无新接口，不持久化。
- **M27（桌面入出馆面板）**：`static/index.html` 在 `.route-bar` 中增加 `#venueGateControl`，`#venueGatePanel` 包含既有 `#dayOrigin` 与 `#hallPanel`，不复制入口业务节点；桌面默认收起，选门时自动展开，浮层不改变地图交互区域。手机隐藏外层按钮，沿用 M24 折叠（随后 fix-m27-mobile-panel 修复了手机地图页面板丢失）。教训：把 DOM 移进 `.route-bar` 时必须检查手机地图页。
- **M40（桌面分栏与地图高度）**：超过 1140px 时，`static/core/panel_resizer.js` 将指针和键盘输入转换为 `static/panel_resizer.css` 的网格比例和画布高度。主页、编辑弹窗和画布的偏好分别存在本机 localStorage，双击删除对应项，不参与账户同步。编辑弹窗仍搬移原画布，MapViewport 监听尺寸并保留 viewBox。清单表头和表体共享滚动容器。SW 预缓存两个资源，Capacitor 复用 core 脚本路径重写及独立样式映射，窄屏沿用原布局。
