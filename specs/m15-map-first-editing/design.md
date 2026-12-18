# 设计：M15 `m15-map-first-editing`

## 1. 渲染
- 摊位格图层：单独的 SVG `<g id="cellGrid">`，按 `map_id` 懒加载；缩放 < 2.5× 时只画岛块外框（离线预计算合并矩形），≥ 2.5× 画单格与 a/b 分隔线；使用 `vector-effect: non-scaling-stroke` 保持线宽。
- 命中检测：不给 4,701 个元素逐个绑事件，统一在地图容器上监听 pointer 事件，把屏幕坐标换算为地图坐标后，用按 `map_id` 建好的网格索引（如 2×2 单位分桶）查找所在格与 a/b 半格。

## 2. 交互状态机
`pan`（默认） / `add`（点地图添加） / `select`（框选）。
- 工具栏三个互斥按钮；`Esc` 或再次点击退出回 `pan`；
- 手机上模式按钮放在地图右下角浮动按钮组。

## 3. 卡片
- 复用现有 `#mapPopover` 结构扩展按钮；手机端复用 M1 底部抽屉。
- 操作调用现有接口：`PATCH /api/booths/<id>`、`DELETE /api/booths/<id>`、`POST /api/route/order`；离线 App 通过 `data_provider.js` 同名方法。

## 4. 与 M12 的关系
- M12 负责已选摊位的半格涂色；M15 的格线图层在其下方，颜色更淡，互不遮挡；
- M12 若尚未合入，M15 基于 M12 分支开发并在评审单写明依赖。
