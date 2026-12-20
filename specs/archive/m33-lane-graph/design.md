# M33 设计
沿用百分比坐标、障碍和四元边；schema_version=2，graph_version 随几何和拓扑变化。单边存储双向展开。按图验证比例尺、节点、边端点和代价。graphStatus/graph_status 返回 state、map_id、graph_version、reason；缺载 loading、损坏 error、版本冲突 stale、有效 ready。旧图版本可空。snapLanePoint/snap_lane_point 复用 M26 障碍约束，返回同图投影或空。

正式生成须用 B 摊格对照官方图、R3 核验中庭四点与障碍；没有可靠几何时保留旧数据，禁止部署样例。

## C109 正式图核对

依据 [Big Sight 1F 楼层图](https://www.bigsight.jp/visitor/floormap/1f.html) 核对东 1–3、东 7、西 1–2 中庭与南 1–2 的相对位置。馆内坐标来自 [C109 B4 当届图](https://www.comiket.co.jp/info-a/C109/C109Map_all_B4.pdf) 前四页对应的原图坐标系。逐图叠加检查岛间走廊、东馆隔墙开口、东 7 斜边、西馆中庭四条边和南馆三段岛排。R3 的 A、B、C、D 分别为 (39.1, 51.5)、(61.6, 51.5)、(39.1, 80.9)、(61.6, 80.9)，中庭内部禁行，四角可转向。

南馆的每百分比米数按摊宽和页面比例估算为 1.4、0.99。几何可达性由实际格表和障碍校验，估算只影响距离和步行时间。双端沿用 M32 缺图提示，有图则纳入寻路。正式图不依赖任何外部临时格表。
