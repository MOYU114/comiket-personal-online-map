# fix-nav-daily-regions 设计

- build_nav_graph.py：e123 横道按两处真实隔墙分段但包含墙侧纵道；保留 e7 斜向 nav edge。
- manual_route_editor.js：增加 axis=diagonal 泳道记录和线段垂直投影；地图编辑器用单位法向量双向偏移并绘制箭头；后端/前端 waypoints 白名单兼容该值。
- db.py：新表主键为 (user_id,event_code,day,map_id,id)；发现旧表无 day 时在同一事务重建并把 JSON body 补成 day=1。regions.py 按配置日程校验具体 day。
- region_store.js 和 region_editor.js：scope、快照、outbox、同步请求和编辑草稿都携带 day；day=1 读取旧 key 作为一次性回退。app.js 在切换日程时重挂载区域。
- API 公共地图数据使用 no-cache；前端 API 请求附带 __CMK_BUILD__（存在时）并使用 cache: no-cache，离线静态回退保持不变。
