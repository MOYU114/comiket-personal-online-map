# 路线图：M15

- [x] 格线图层（分级渲染、懒加载）+「显示摊位格」开关（`GET /api/booth-cells` + `<g id="cellGrid">` 双级 LOD `<path>` 合批渲染）
- [x] 地图坐标 → 格子/半格命中检测（`static/core/map_editor.js` 2×2% 网格索引，C109 全部 4,701 格 9,402 半格 100% 命中）
- [x] 点地图添加模式 + 预填表单（空格预填展位号/展馆/坐标，已有摊位直接打开卡片不重复添加；暴露 `window.ComiketMapPickBooth` 供 M18 联动）
- [x] 地图卡片：优先级、已买、加入/移出路线、前后调序、编辑、删除（PC 浮窗 + 手机底部抽屉 + PC 悬停提示）
- [x] 框选批量操作（`select` 模式 + PC `Shift+拖拽` + 批量工具条 + `POST /api/booths/batch` 定向批量接口与离线 `data_provider.js` 对齐）
- [x] 平移惯性、双指缩放、模式切换（`pan`/`add`/`select` 互斥 + `Esc` 退出 + 手机右下角浮动按钮组）
- [ ] （待确认）拖动序号调序
- [x] 手机与 PC 性能测试，更新 testing.md，提审
