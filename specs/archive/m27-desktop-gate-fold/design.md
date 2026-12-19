# M27 设计

## 结构
`static/index.html` 在 `.route-bar` 中增加 `#venueGateControl`，其按钮与票种、编辑动线、规划设置同级；`#venueGatePanel` 包含既有 `#dayOrigin` 与 `#hallPanel`，不复制入口业务节点。

## 交互
- 桌面 `#venueGateToggle` 控制 `#venueGatePanel` 的 `hidden`、`aria-expanded`，默认关闭。
- `hall_entrances.js` 继续渲染既有门列表和确认/取消；每次重绘同步按钮摘要，展开时不因门选择丢失。
- 选择门进入 draft/picking 时自动展开并保持面板可见；取消/确认后保留当前桌面展开状态，默认初次仍收起。
- 手机隐藏外层桌面按钮，让 `mountHallSettings()` 的 M24 内部折叠开关继续生效。

## 布局
桌面 `.workspace` 维持双列 `align-items:start`；右侧 `.list-scroll` 使用既有 `max-height`/`overflow-y:auto`。外层入出馆面板是 route-bar 内的绝对定位浮层，不增加收起态地图高度；展开时覆盖在地图卡片上方，不改变地图 viewport 交互区域。移动断点恢复普通流布局。

## 风险与兼容
不改 `starts`、`ends`、`visit`、`preview`、`confirmVisit` 逻辑。新增 DOM/CSS 仅负责折叠壳层；门确认/取消仍由事件委托处理。
