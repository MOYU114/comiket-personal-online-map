# 设计
start/end 为 null、booth(map_id,booth_id) 或 lane(map_id,x,y)。按日解析记录，忽略外部摊位坐标。双端先固定顺序再按 E planDay 分段，C 验图吸附；旧图沿用 M26，同图不依赖 E。相同摊位有其他站时拒绝重复固定。无站且无端点报错，单点零距离。相邻同图段沿用 M29，失效提示。未知转场单列。
