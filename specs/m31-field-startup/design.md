# M31 现场启动 · design

基线 f7396a5：loadUserData 等待 refreshRouteAndRender，restore 等待 localRoute → ensureNavGraphOffline；预载吞错。改为首绘后后台校验路网、按需恢复动线；复查用户、代次、日期及刷新序号，过期回调丢弃。复用旧图和 SW 静态资源，兼容可选 graphStatus。

首绘后按图校验，获取图 5s，恢复 10s 超时使旧序号失效；按钮重试。C graphStatus 可选，无路网不阻塞清单。
