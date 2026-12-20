# M35 设计

route_groups.planDay / plan_day 接收 ({day,start,end,ordered_ids}, targets, config)。按当日 id 建索引，摊位端点从索引解析并固定首尾，同一摊只消费一次，泳道由 D 验证。相邻 map_id 相同才合并。输出 {day,segments:[{map_id,ordered_ids}],transfers:[{after_index,from_map_id,to_map_id,duration_sec}]}。有向 zone_transfers 的 mins 四舍五入成秒，缺失返回 null；D 累加时间。展示按段列站序及已知转场小计，未知单列，保持旧路线兼容。
