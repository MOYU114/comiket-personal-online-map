# M32 design

按 contract-v1.md 注册键、图片和 SVG 尺寸；用页内图元和编号生成 map_id:block:number，左上为原点，百分比界限 0–100。保留独立 hall 字段。验证旧图及摊格一致、拒绝错误资源与越界。

scope_exempt: Coordinator 授权双端 coords、backend/booth_identity.py、static/core/booth_selector.js、双端 catalog_csv 处理南馆大小写与缺号，前端 identity 复用 selector；scripts/*booth_cells.py 和 fetch_maps.py 负责合册提取校验。仅忽略本树 .m32-check 临时产物。
