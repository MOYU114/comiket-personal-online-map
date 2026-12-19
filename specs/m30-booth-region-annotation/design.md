# M30 详细设计 · editor

基线 deea372 已包含 M26。M12 个人多边形和 M23 方向保持不变；M20 的 cellsMarkup 仅改灰色与几何绘制，不改路径控制。M15 的 cellGrid 继续画 LOD 细线；额外建立 pointer-events:none 的区域层，位于真实灰格和个人目标之间。按顶层可见区域分组拼接缓存的整格 path，避免叠色；预览只改少量路径。使用官方 key → 多边形、中心索引；屏幕经 MapViewport 逆变换，框按中心，点按 M15 命中。无岛间占位符，路网不消费区域数据。

## 编辑状态

浏览 → 管理或新建 → 草稿 Set（追加、扣除、切换，历史按手势记录）⇄ 属性 → 保存或放弃。编辑已存区域时排除旧范围再合成预览。选择时捕获单指和鼠标，第二指取消预览并锁到全部抬手，以双指中点和平移量控制视口。阻止透传至清单和动线；结束还原。地图或账号切换清理草稿。格子可打开所有归属；个人详情保留原操作。纯文本节点或 escapeHtml，限制颜色与透明度。

## 同步

独立 region_store 使用 ComiketIDBStore 元数据，键含用户、event_code、map_id，无 day。记录 id、event_code、map_id、name、note、color、opacity、cell_keys、z、visible、version、updated_at。仅确认后本地提交，按 ID 排队（删除亦然），启动、联网、重新聚焦时同步。认证 POST /api/regions 合并变更并返回该账户完整快照；服务端检查账号断言、届次、地图和真实键，SQLite 事务隔离；同一 ID 以服务端最后接收为准，异 ID 不覆盖。同步失败保留待发，旧账号回包不更新当前界面。复用备份与 SW 预缓存。无新地图服务或权限。
