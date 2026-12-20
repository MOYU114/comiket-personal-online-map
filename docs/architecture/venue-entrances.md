# 入口、出口与馆间转场

> 本文是 [架构总览](./README.md) 的分篇。新增或改动本领域的模块时，在这里补一段：写清模块文件、数据流，以及 Web 和离线端分别怎么做。

> **状态：已取消（jing 2026-12-20 定）。** 不再做固定出入口：不选入口/出口门，路线从当天首摊画到末摊，见 [宪章](../constitution.md) 的决策记录。移除工作由 M39（`feat/m39-remove-venue-doors`）负责；下文是取消前的设计，只供 M39 移除时参考，不要再在这一块加功能。

已知问题：桌面端部分出入口加载不出来（2026-12-20 jing 反馈，另行排查）。

## 现有设计（Issue #1：fix-hall-entrances、venue-followups）

**配置与通行条件**　`data/event_config.json` 的当天起点已统一到 `hall_entrances.doors`（11 个新门位 `E1a`…`W2b`），顶层 `entrances` / `default_entries` 名单已移除；`hall_entrances.default_entries` 给出每日默认（`E1a`/`E1a`/`E7a`），`legacy_entries` 提供 7 个旧 ID 到新门位的迁移映射。`hall_entrances` 按届次提供 `e123`、`e7`、`w12` 的门位，验票提示不授予通行权限；门位按 `direction` 区分入口（`in`/`both`）与出口（`out`/`both`），均须 `status=verified`、日期、时段、文本字段、唯一 ID 和路网挂接全部满足。Web 读取 `/api/config` 和 `/api/nav-graph`，Android 使用打包的同届配置与路网。`backend/hall_entrances.py` 与 `static/core/router.js` 同构提供 `day_start_doors`、`normalize_entry_id`、`default_entry_id`、`resolve_day_entry`，`plan_route`、`read_route`、离线 `route_plan.js` 和 Markdown/PDF 导出共用；保存的旧起点在读取时自动迁移并回写。缺少匹配的分馆规则的其他届次沿用原有路由格式。

`backend/hall_entrances.py` 与 `static/core/hall_entrances.js` 同构实现门位筛选、校验和馆内首尾段计算；`backend/router.py` 和 `static/core/router.js` 先校验门 ID 唯一性、馆别、方向、状态、证据、日期、坐标与路网挂接，再按预计到门或离摊时间检查左闭右开的开放时段。时间未知时只接受覆盖全天的时段。有首摊或末摊时还要验证可走路径。状态允许 `verified` 与 `unverified`；未核实门允许手选（界面和导出标「未核实」），自动排序仍将已核实门置前；只有关闭、方向不符、不可达或非法状态返回 400。C109 的 11 个门位已对照 Big Sight 官方总图和 C109 会场图标记为 `verified`、`direction: both`、`days: [1,2,3]`、`windows: [[0,330]]`，东1–3 上沿外墙卷帘门不加入。

**路线计算**　首站和跨图到访以届次、日期、来向图、目标图及首摊 ID 标识。再次进入同图可另选门，同图续站不重复计费。优先采用有效的本次选择，其次使用同图当天起点，再按来向或首摊所在厅、可走距离和门 ID 排序。GPS 在首摊同图时可临时接管起步位置。

- `zone_transfers` 估算到目标馆门口，峰时修正只计一次。M13 从门内 `ax/ay` 到首摊挂接点寻路并逐段检查碰撞，`x/y` 用于地图标记。评分和最终时间轴共用分段成本，馆内按到门时的速度计时，排队另计。
- 已在馆内时从指定时间和可走点出发，换馆成本为零。无有效起点时保留目标和已知成本，首段及受影响的时间待定，不跨图直连。Markdown 和 PDF 分列换馆与首段，PDF 只在相应分图标记已知起点。

**交互与会话**　`static/core/hall_entrances.js` 管理分馆面板、SVG 入口圆标和出口方标、预览。无当前目标时从 `availableEntrances` / `availableExits` 取门，有目标时入口使用该次 `arrival.candidates`，出口使用该次末摊 `departure.candidates`；无可用出口显示「本馆暂无已核实出口」，不伪造路线。门标与路线开关分开，预览只显示一条虚线。确认后按日保留到访入口、出口选择及站序。**登录后**经 `provider.loadVenueChoices` / `saveVenueChoices` 存到服务端 `user_settings.venue_choices`（按 `user_id` + `event_code` 分组，`GET` / `POST /api/venue/choices`），换设备可读回；远端为空而本地有选择时自动上推。水合用竞态令牌，写入用串行 Promise 链（`flushChoices()` 暴露给测试）。**未登录**仍只写浏览器本地存储 `comiket:hall-visits:v1:<event>:anonymous`，离线 Provider 使用 `venue_choices:<event>` 元数据键。刷新或切换日期后回读并重新校验；失效项丢弃并提示，用户或届次变化时清空。预览和刷新分别校验请求序号与上下文，选点要与 M15 加摊、M20 草稿和 M21 改位互斥；M20 确认后重新套用有效入口/出口选择。

**数据边界**　`static/core/data_provider.js` 将 Web 临时选择放入 [POST 请求体](../api.md#分馆入口出口与馆内首尾段)，Android 从 SQLite 读取清单并在本地计算；PDF 导出改由 POST 传递同一份选择。Web 断网重算依赖已加载的路网和权重。自选位置不写入清单、动线偏好或云同步数据，也不进入 URL 或日志。动线确认仍由 M20 负责。当前 Web 临时重算、权重预览和带分日选择的导出直接调用 `plan_route`，与 M20 的 `read_route`、`export_routes` 分开，尚需验证确认版票种、站序和锁能否完整保留。
