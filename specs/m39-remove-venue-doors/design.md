# M39 · design

Python 与 JS 路由采用无初始站状态，首站零接入，后续同图沿路网、异图只计一次 zone_transfers，不跨图画线。移除门资源、选择事件、偏好同步与导出参数。空清单无端点。scope_exempt: backend/route_plan.py、static/core/route_*.js 去除编辑器固定门依赖；static/core/data_provider.js、static/sw.js 清理请求和缓存。共享文件逐个核对 120 行。
