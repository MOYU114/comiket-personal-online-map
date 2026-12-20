# M39 首末摊和馆间转场

`backend/router.py` 与 `static/core/router.js` 从首个未完成摊位开始，到最后一个有效摊位停止。未选通道且没有有效站点时端点为空。M34 仅为用户主动选取的通道增添首段或末段，重排时固定显式选择的摊位端点。首站无接入成本，排队仍计时；Python 与 JS 用两个重合的通道侧半格锚点（ax/ay，缺失时回退 x/y）表达零长段，兼容按首尾读取路径的导出和离线端。已完成站不改变前站，跨图不产生折线。实时 GPS 的临时定位不属于固定门。

同图按路网、墙体障碍和通行规则计算，保留 M29 手动走法。异图只计一次 `zone_transfers`，不连接两张图的坐标。`backend/exporter.py`、`backend/pdf_exporter.py` 与手机、桌面共用路线分段。

`backend/server.py`、`static/core/data_provider.js` 不再同步门偏好，旧数据库字段和本地存储不主动删除。`static/sw.js` 不缓存门模块。M20 站序、票种和锁独立保存。
