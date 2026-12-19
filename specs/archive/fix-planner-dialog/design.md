# 设计：沿用原生弹窗与现有表面色

`static/index.html` 中的 `#plannerDialog` 同时是原生 `<dialog>` 和 `.modal`。`static/styles.css` 的 `dialog.planner-dialog` 比 `.modal` 优先级高，未定义的 `var(--card)` 使背景在计算值阶段失效，不能回退到 `.modal` 的白底。外部 `::backdrop` 不是问题来源。

- 在弹窗本体使用已有的不透明 `--surface`，变量缺失时回退到 `#fff`。不在子块分别补底色，不改变遮罩的颜色、模糊或地图样式。
- 针对无 `open` 属性的规划弹窗覆盖 `.modal` 的 `display: flex`；打开时仍使用纵向弹性布局和原生 `showModal()`，不影响其他弹窗。
- 保留 `.modal-body` 的纵向滚动和窄屏单列布局。实测窄屏上滑到底后滚动会传递给背景页，仅在 `.planner-layout` 使用 `overscroll-behavior-y: contain`，不锁定整个页面。手机从「路线」页打开，不在「地图」页另加入口。
- 保持 `static/app.js` 草稿、预览、保存和重新计算路线的处理不变。用浏览器计算样式、几何尺寸及真实交互核对 CSS 层叠结果。
