# M33 设计
沿用百分比坐标、障碍和四元边；schema_version=2，graph_version 随几何和拓扑变化。单边存储双向展开。按图验证比例尺、节点、边端点和代价。graphStatus/graph_status 返回 state、map_id、graph_version、reason；缺载 loading、损坏 error、版本冲突 stale、有效 ready。旧图版本可空。snapLanePoint/snap_lane_point 复用 M26 障碍约束，返回同图投影或空。

正式生成须用 B 摊格对照官方图、R3 核验中庭四点与障碍；没有可靠几何时保留旧数据，禁止部署样例。
