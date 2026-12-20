# M32 design

R1：移除残缺 s12 grid；双端 router 按当日目标和实际路网、正有限比例尺隔离南馆，复用 warnings，保留源清单与旧图。

按 contract-v1.md 注册键、图片和 SVG 尺寸；用页内图元和编号生成 map_id:block:number，左上为原点，百分比界限 0–100。保留独立 hall 字段。验证旧图及摊格一致、拒绝错误资源与越界。

scope_exempt: Coordinator 授权双端 coords、backend/booth_identity.py、static/core/booth_selector.js、双端 catalog_csv 处理南馆大小写与缺号，前端 identity 复用 selector；scripts/*booth_cells.py 和 fetch_maps.py 负责合册提取校验。仅忽略本树 .m32-check 临时产物。

M32 R1：`data/event_config.json` 经 `/api/config` 透传。仅 `maps.s12.route_optional_when_missing === true` 且同活动、同版本图确实缺该键时，M31 启动可略过此馆并显示 `route_unavailable_message`；不得改清单、伪造 ready 或跳过损坏图。真图存在时按正常校验，双端 router 按实际路网规划。

前置 M31 8f508b611aef6241798af3036aa2d09c20f2aa85（共同基线 9a0ff81，排除评审文件），同步 main 8c8c07e。scope_exempt: jing 授权仅在 M32 修改 static/core/pwa_startup.js 的路网状态、启动判定与提示；不改请求表或账号代次。
