# M39 · design

Python 与 JS 路由采用无初始站状态，首站零接入，后续同图沿路网、异图只计一次 zone_transfers，不跨图画线。移除门资源、选择事件、偏好同步与导出参数。空清单无端点。scope_exempt: backend/route_plan.py、static/core/route_*.js 去除编辑器固定门依赖；static/core/data_provider.js、static/sw.js 清理请求和缓存。共享文件逐个核对 120 行。

先校验整日 ID，再对候选及指定站序同步剔除无图南馆，保留 warnings。首摊用其 ax/ay 重合点表示零长段，首站排队照计。旧配置、选择请求不参与计算，已有库列不做破坏性迁移。普通 Web/原生读取未保存日期传清单 ID；PWA 快照按同届筛选后沿用已有顺序，不改变 M31 请求生命周期。
