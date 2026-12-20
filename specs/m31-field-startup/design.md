# M31 现场启动 · design

基线 f7396a5：loadUserData 等待 refreshRouteAndRender，restore 等待 localRoute → ensureNavGraphOffline；预载吞错。改为首绘后后台校验路网、按需恢复动线；复查用户、代次、日期及刷新序号，过期回调丢弃。复用旧图和 SW 静态资源，兼容可选 graphStatus。

R1/R2：路网获取保留 5s。GET/POST route 独立于启动预算，以身份代次、日期、清单与参数共享在途结果；慢响应保留 token，完成时核对账号和日期。缺图只禁用涉及该图的规划。
