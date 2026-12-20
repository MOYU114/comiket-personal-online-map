# 布局与交互

独立的 static/core/panel_resizer.js 绑定三个静态 separator，static/panel_resizer.css 仅在桌面启用。竖条占独立网格轨道，其余空间按比例分配并限制两端最小值。主地图底条与画布同级，弹窗搬移原画布时不带走底条。高度默认按地图比例，限制在 280px 至视口高度（上限至少 480px）。清单跟随左栏，表格在单一容器内双向滚动。

Pointer capture 隔离拖动，按帧更新 CSS 变量。取消、失焦、断点切换时收尾。箭头按 10px 微调，Home/End 到边界。ResizeObserver 更新 ARIA 像素值。由已有 MapViewport 响应画布尺寸变化，不重置 viewBox。

localStorage 分三个键存比例或像素值，仅在用户完成调整时持久化，复位删除对应键，异常时保留内存交互。离线 Web 预缓存脚本及样式，Capacitor 使用相对路径。
