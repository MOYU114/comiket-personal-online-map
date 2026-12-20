# 接口文档（REST API）

### M30 · POST /api/regions

登录后传 `{user_id,event_code,day,map_id,changes}`。身份由会话决定，user_id 仅作一致性断言；`day` 必须是活动配置中的具体日程（1/2/3），`day=0` 不允许写入。空 changes 读取，最多 16 个同图变更，实体含 id、event_code、day、map_id、name（1–80）、note（最多4000）、color（#RRGGBB）、opacity（0.1–0.85）、visible、z、cell_keys（官方键）。删除传 `{id,deleted:true}`。整批校验后事务写入；返回 `{regions:[...]}`，含 day、version 和 updated_at。区域按 `(user_id,event_code,day,map_id)` 严格隔离，版本也按日分开；错误请求 400，未登录 401。

后端是基于 Python 标准库的 HTTP 服务（`backend/server.py`；仅 PDF 矢量导出需要可选依赖 PyMuPDF）。写接口要求 `Content-Type: application/json`，登录态通过 HttpOnly Session Cookie 传递。

## 公开接口（无需登录）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/healthz`, `/api/health` | 健康检查与 GCS 持久化状态 |
| `GET` | `/api/config` | 届次配置、只读 `passage_rules`、优先级定义与登录能力配置 |
| `GET` | `/api/booth-cells` | 官方摊位格库与预计算岛块外框（支持 `?map_id=e123\|e7\|w12\|s12&event=C109`；响应 `no-cache`，保留 gzip 与 `Vary: Accept-Encoding`） |
| `GET` | `/api/skills/comiket-x-research` | 获取标准 AI 参展调研 Skill（默认返回 JSON `{ok, name, filename, content}`；`?download=1` 下载 `comiket-x-research-SKILL.md`；`?format=text\|md\|markdown\|raw` 返回纯 Markdown；文件缺失时返回 `404`） |
| `GET` | `/api/nav-graph` | 当前届次（或 `?event=C109`）的官方通道导航图 JSON（响应 `no-cache`，供前端同构寻路与离线回退使用） |
| `GET` | `/api/auth/me` | 当前登录态与用户信息 |
| `POST` | `/api/auth/register` | 邮箱注册并下发 Session Cookie |
| `POST` | `/api/auth/login` | 邮箱密码登录 |
| `POST` | `/api/auth/google` | 校验 Google ID Token 登录或自动注册 |
| `POST` | `/api/auth/google-token` | 使用 Google Access Token 登录或自动注册 |
| `POST` | `/api/auth/logout` | 注销当前 Session |

### 公开静态数据文件（Service Worker 离线缓存）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/data/<file>` | 只读白名单公开文件：`event_config.json`、`booth_cells_<EVENT>.json`、`nav_graph_<EVENT>.json`、`nav_obstacles_<EVENT>.json`、`booths.example.csv`；其余路径（含 `booths.csv`、`comiket.db`、`.env` 等）一律 `404`。供 Service Worker 预缓存与离线回退使用，响应带原有安全头且可公开缓存。 |

## 个人数据接口（需登录，按 `user_id` 严格隔离）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `POST` | `/api/auth/password` | 设置或修改登录密码 |
| `GET` | `/api/booths` | 返回当前用户本届 `booths`（含 `event_code` 和 `updated_at`）及 `unassigned_count`。无届次列的 C109 旧库升级后记录直接可见；兼容参数 `?scope=unassigned` 仅返回本人仍为空届次的记录 |
| `POST` | `/api/booths` | 按参展日及展位核对占用；无 `id` 新增，有 `id` 按版本更新 |
| `POST` | `/api/booths/confirm-event` | 兼容接口，正常升级无需调用。提交 `event_code` 和本人所有空届次记录的 `versions: [[id, updated_at], …]`，完整匹配时补记届次并返回本届全量清单。本届可已有记录；归属或版本冲突返回 409 `BOOTH_STALE`，不部分写入 |
| `PATCH` | `/api/booths/<id>` | 局部更新优先级、勾选、预算、已买状态或备忘 |
| `DELETE` | `/api/booths/<id>` | 删除指定摊位 |
| `POST` | `/api/booths/batch` | 批量操作（`wall_to_s`、`clear_day`、`reset_order`；以及按 `booth_ids` 定向的 `set_priority`、`set_bought`、`remove_from_route`、`add_to_route`） |
| `POST` | `/api/booths/import-preview` | `csv_text` 与可选 `column_map` → `format`、`event_name`、`event_mismatch`、`colors`、`color_map`、`column_map`、`rows`，不写入摊位 |
| `POST` | `/api/booths/import-csv` | 兼容旧版 `csv_text`，或提交确认后的 `rows` 与可选 `color_map`。行模式默认合并，显式 `replace: true` 覆盖。返回 `booths`、`count` |
| `POST` | `/api/booths/refresh-heat` | 通过 X 公开接口批量补全画师热度数据 |
| `GET` | `/api/route` | 依次读取当天确认版、旧手排或添加顺序（参数：`day`、`mode`、`ticket`）；读取、切日和导出均不按策略重排 |
| `POST` | `/api/route` | 只读重算，可传 `ordered_ids`。直接返回路线对象，不保存选择或站序 |
| `POST` | `/api/route/preview` | 只读模拟完整草稿，可指定一次性策略和多组选区；返回 `route`、`groups`、`request_id` |
| `POST` | `/api/route/confirm` | 校验并原子保存路线、全局偏好或两者；返回 `route`、`booths`、`request_id` |
| `GET` | `/api/settings/planner` | 获取当前用户的生效参数 `weights` 和系统默认参数 `defaults` |
| `POST` | `/api/settings/planner` | 保存 `{"weights":{…}}`，返回生效参数及默认值。传入 `preview: true` 与路线参数可只预览，响应另含 `route` |
| `POST` | `/api/route/order` | 仅旧客户端尚未建立 M20 方案时可写旧手排。已有方案拒绝此接口与 `reset_order`，改用显式确认 |
| `POST` | `/api/coords/resolve` | 解析展位号对应的展馆与地图坐标 |
| `POST` | `/api/x/parse` | 抓取 X 链接或从粘贴文本中提取摊位信息（仅传 `url` 时若抓取失败返回 `422` `X_NOT_VISIBLE` 表示锁推/私密/看不到账号，或 `504` `X_NETWORK` 表示上游抓取服务超时/连不上；传 `raw_text` 时走本地正则提取） |
| `GET` | `/api/export/markdown` | 导出 Obsidian Markdown 清单 |
| `GET` | `/api/export/pdf` | 导出 Web Catalog 风格矢量路线图 PDF（参数：`day` 默认 `1`，`0` 表示导出全部日程；`mode` 默认 `smart`；`ticket` 缺省读取当天确认值或 `early`；图层参数 `show_grid`、`show_regions`、`show_route`、`show_unselected`、`show_labels` 均接受 `1|0`，缺省分别为 `0|0|1|0|0`；响应 `application/pdf`，`Cache-Control: no-store`） |
| `POST` | `/api/export/markdown` | 按日传入临时站序，返回 `{"markdown":"…"}`，`download=1` 时返回 Markdown 文件 |
| `POST` | `/api/export/pdf` | JSON body 按日传入临时站序及上述五个 `show_*` 布尔开关（可用 JSON `true/false` 或 `1/0`）；`day` 默认 `1`，`0` 表示全部日程，返回 `application/pdf` |
| `GET` | `/api/export/csv` | 下载 CSV |

### M39、M37、M34 站序与端点

默认 `entry` 和 `exit` 是当天首末有效摊位，空清单为 `null`，单站步行零。`ordered_ids` 表示实际步骤顺序，`segments` 按连续地图分段，`transfers` 依次给出 `from_map_id`、`to_map_id`、`after_index` 和 `duration_sec`。跨图步骤有 `cross_hall`、`via`、`leg_meters`、`leg_mins`，没有连线。历史门参数忽略，不回写。

`POST /api/route` 临时查看、`POST /api/route/preview` 预览和 `POST /api/route/confirm` 确认均可提供 `start`、`end`。传 `null` 恢复自动。摊位示例 `{"kind":"booth","map_id":"e123","booth_id":"demo1"}`，须为本人当日未买摊位。泳道示例 `{"kind":"lane","map_id":"e123","x":94.93,"y":58.45}`，返回同图路网吸附后的坐标。两个通道点之间可以没有摊位，末段折线见 `segments[].exit_pts`。失效的已存摊位端点按自动处理，返回 `inactive_endpoint` 警告。

`edit.insert_id` 表示最近加入、可请求顺路插入的站点。策略只在预览时执行，确认保存预览站序与端点。预览超过 3 秒显示耗时，15 秒后前端取消并忽略迟到结果。`ordered_ids_by_day` 仅替换指定日期的临时导出顺序，其余日期仍沿用清单。

### M20 第 4 期通行规则（只读配置）

通道单行/封路规则由 `/api/config` 的 `passage_rules` 下发，**没有写入接口**（编辑入口归动线编辑器 scope）：

```json
"passage_rules": {
  "event_code": "C109",
  "rules": [
    {"id": "rule-1", "map_id": "e123", "kind": "one_way", "status": "verified",
     "from": {"x": 50, "y": 50}, "to": {"x": 75, "y": 50},
     "days": [1, 2], "windows": [[0, 330]], "evidence": "官方案内 …"}
  ]
}
```

- `kind`：`one_way` 允许 `from→to`、禁反向；`closed` 双向禁行。`from`/`to` 为地图百分比坐标，按 0.75 容差匹配 M13 nav 边端点，匹配不到则忽略。
- `event_code` 必须等于当前届次且 `rules` 非空才启用；`status` 非 `verified`、`days` 不含当天、`windows` 不覆盖 [0,330) 或未包含当前时刻的规则不生效。C109 当前为 `rules: []`，不新增无官方依据的规则。
- 启用时寻路改用有向邻接表，禁用同通道边直连快捷路径与预计算无向距离缓存；`plan_route` 把当日与已知时刻透传至寻路，米数、分钟数、`corridor_pts`、总时长及 Markdown/PDF 导出均遵守规则。Web (`static/core/router.js`) 与后端 (`backend/router.py`) 同构，`activePassageRules` 可由前端查询活动规则。

### 动线草稿与确认（M20 第 1～2 期）

`GET /api/route?day=1` 顶层 `preferred_side` 缺省为 `left`。`edit` 提供 `fixed`（含旧手排）、`legacy`（仅有旧手排，尚未确认完整方案）、`revision`（从 0 开始）、`version`、`side_version`、`context_changed`、`mesh`、`locks` 和 `invalid_locks`。两个版本为不透明字符串，不能互换。未传票种时还原当天确认值。首读可以记录未确认的成员快照，供后续识别新增摊位。日程切换后重新读取，不能复用上日版本。

预览请求示例（假定当天仅有以下三个虚构站点）：

```json
{"day":1,"ticket":"early","version":"<edit.version>","ordered_ids":["demo1","demo2","demo3"],"locks":[["demo1","demo2"]],"unlocked":[],"strategy":"shortest","selected_ids":["demo3","demo2","demo1"],"request_id":7}
```

- `day` 为具体日期，`ticket` 与读取时相同。`ordered_ids` 是当天全部有效 ID 的排列，已买站保留原位；`locks` 仅接受同图可达、有向相邻的 ID 对。`unlocked` 必须恰为相对已保存版解除的对，包括失效段；无解除可省略。摊位只传 ID。没有摊位时可保存或清空自选通道端点，亦可解除残留锁。
- `strategy` 可选 `heat`（纯热度）、`smart`（综合步行、排队和热度）、`strict`、`shortest`；不传时只校验手排。省略 `selected_ids` 为全天，空数组不生成，非连续选区仅在选中的原槽位之间调换。显式 `start` / `end` 优先，缺省不固定原首站。`insert_id` 只用于新增摊位顺路插入，不能与策略同时传。`groups` 返回从 1 起的 `first`、`last`、`reason` 和变化的 `boundaries`。仅预览支持这两个策略字段。可选整数 `request_id` 原样返回。
- 确认提交**预览后的完整站序与锁对**，不再调用生成策略。混合确认加 `preferred_side`（`left` / `right`）及 `side_version`。仅改偏好示例：`{"day":1,"preferred_side":"right","side_version":"<edit.side_version>"}`，不确认路线，不改变路线版本。任何一项失败全部回滚。版本冲突返回 HTTP 409 `ROUTE_CONFLICT`，非法输入、主动拆锁或删除锁端点返回 400。
- Sheets/CSV 仍只交换清单与兼容站序，不包含锁或通行偏好。若外部覆盖导致锁失效，保留原记录、提示修复，拒绝导出错误路线。离线 Provider 对应 `planRoute`、`previewRoute`、`confirmRoute`，以本地 SQLite 身份为边界，确认成功后才推进 `sync_version`。

### 手绘路径与途经点（M20 第 3 期）

预览与确认请求可带 `manual_paths` 数组（最多 200 段）；省略时沿用已保存值，显式传 `[]` 清除全部手绘并恢复自动最短。每段格式：

```json
{"pair":["demo1","demo2"],"pts":[{"x":69.5,"y":30},{"x":68.48,"y":30},{"x":68.48,"y":42},{"x":71,"y":42},{"x":71,"y":50}],"waypoints":[{"x":68.48,"y":42,"axis":"vertical"}]}
```

- `pair` 必须是当前顺序中的有向相邻站点，两端同图且非跨馆；`pts` 为 2～64 个底图百分比坐标，超出 `0–100` 或非有限数返回 400。`waypoints` 为 0～32 个用户途经点，须落在可走泳道（M13 路网边）上且落在重新生成的折线上；`axis` 仅记录吸附泳道方向（`vertical` / `horizontal`）。
- **客户端提交的 `pts` 不作为最终几何**：服务端按 `waypoints` 依次用 M13 路网最短路拼接重新生成规范 `pts`（起点 → 各途经点 → 终点），逐段校验不进入摊位格内部（店舗区块障碍矩形），斜穿摊位或任意直角硬连返回 400。规范点坐标取整到 2 位小数。自选通道点与首末摊之间不可手绘，因为 `pair` 只接受两个已选目标构成的有向相邻对。
- 服务端把规范 `pts` 写回对应 `steps[].corridor_pts` 并标 `manual_path=true`，在顶层 `manual_paths` 与 `edit.manual_paths` 返回归一化结果；离线 Provider 同构校验并随 `route_plans` 保存。按 `pts` 加权长度重算该段 `leg_meters` / `leg_mins`，顺序推移后续 `eta_min` / `leave_min` 及全天里程、时间与结束时刻；清除手绘后恢复自动最短的原值。切换策略或调整站序时，仍相邻的手绘段保留，不再相邻的段自动丢弃；锁定段仍拒绝拆分、反转或覆盖走法。读取已保存方案时逐段容错：端点摊位被删除/改日/设为 NONE，或路网升级后重新生成失败的段单独丢弃并回到自动最短，返回 `edit.invalid_manual_paths` 与 `code: invalid_manual_path` 的告警，不影响当天读取、导出和进入编辑；删除摊位、改日期、设 NONE（含批量）时同步清掉涉及该摊位的 `manual_paths`。离线 Provider 语义一致。
- 本接口不接受客户端构造的图边或通行规则；单行、封路、实体障碍与馆间连接由场馆配置和路网提供，编辑模块不写入 `data/event_config.json`。
- 站点范围限本人、本届和指定日期。移日或变更锁定端点的位置前须先解锁；未锁站移日后保留两日其余站点相对顺序，在目标日已确认的动线末尾追加。确认站序后应使用响应中的最新清单版本再编辑展位。

### 单条展位写入（M21）

登录用户由会话确定。表单新增提交 `event_code`、`day`（本届具体参展日）、`booth` 和摊位信息，例 `{"event_code":"C109","day":1,"booth":"東1 カ-04a","circle":"架空样例社"}`。不以账号或名称作为合并键。显式编辑或回填后提交 `id`、`event_code`、读取时的 `expected_updated_at` 和实际修改项。例如只加链接时传 `links: [{"label":"目录","url":"https://example.test/catalog"}]`，保留原标签、顺序和隐藏字段。仅接受 HTTP(S)。`updated_at` 作为不透明版本原样回传。

成功新增返回 201，更新返回 200，均含 `booth`、`booths`、`updated`。同一用户同届同日的 A、B 可独立添加；整桌与半桌重叠、席位不明且同桌已有记录、同一企业馆号及编号重复均返回 409 `BOOTH_CONFLICT`，`force_new` 不能绕过。目标版本已变、记录已删除或不属本届返回 409 `BOOTH_STALE`。冲突响应含 `error`、`code` 和仅限本人可见的 `candidates`；先重读并核对，不自动另存或覆盖。显式馆号不符返回 400 `BOOTH_HALL_CONFLICT`，其他无效字段返回 400。影响位置的 `PATCH` 同样核对占用。Android 离线 `upsertBooth` 使用相同的版本与冲突语义。

### 热度计算与手动覆盖

提交空的 `weights` 对象可恢复默认。类型基础分 `tier_base`、连摊加分 `double_bonus` 和风险分 `risk_points` 均为 0–100。四项 `component_weights` 各为 0–1，不能全为零。优先级系数 `priority_urgency` 为 0–5。越界时返回 HTTP 400。缺失策略 `missing_strategy` 默认 `mean`，可选 `median` 或沿用旧版 `ignore`。预览不会保存权重或改写清单。

摊位接受 `heat_override`（0–100，清空恢复自动）和 `popularity_preset`（cold、normal、hot、very_hot）。手动分优先。路线、调序、Markdown 和 PDF 均读取登录用户的设置。

### CSV 预览与确认

浏览器先按 Header 指定编码或 UTF-8、CP932、EUC-JP 顺序解码。`column_map` 用原始列名映射标准字段，空字符串表示忽略。`rows` 中有来源行号 `source_line` 和 `status`，取值为 `ok`、`day_mismatch`（确认前须修正）、`booth_unresolved`（空展位保留为待补，不参与规划）。`color_map` 的键为 0–9 的字符串，值为 S/A/B/C。无账号时按日期、标准展位、社团合并，缺社团时按画师名替代。

## 云盘同步接口（需登录）

`push` / `pull` / `pull/preview` / `create-sheet` 需要在请求头 `X-Google-Access-Token` 中携带用户本人的 `drive.file` 授权 Token，后端会校验其 `sub` 与当前登录用户一致。

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/cloud/status` | 个人表格状态：`sheets_configured`、`sheet_url`、`last_sync_at`，未绑定时无链接且自动推送关闭；GCS 状态独立 |
| `POST` | `/api/cloud/settings` | 保存工作表名和自动推送偏好；绑定 `google_sheet_id` 必须校验本人 `X-Drive-Access-Token`，换表默认关闭自动推送 |
| `POST` | `/api/cloud/create-sheet` | 在用户本人云盘中新建 Comiket 表格并绑定 |
| `POST` | `/api/cloud/push` | 推送当前清单到绑定的表格 |
| `POST` | `/api/cloud/pull/preview` | 预览从表格拉取的差异 |
| `POST` | `/api/cloud/pull` | 从表格拉取（合并或覆盖） |

## M32 · C109 分图

GET `/api/config` 的 maps 顺序为 e123/e7/w12/s12。GET `/api/booth-cells?map_id=s12` 返回南馆 900 格；未知分图 400。南馆显式馆别配小写区块，南2 b-10b 与東7 B-10b 不同，缺号不估算。

## M33 · 四馆通道路网

`GET /api/nav-graph?event=C109` 返回 `event`、`schema_version: 2`、`graph_version`、`generated_from` 和 `maps`。未知届次返回 404。四馆各自记录 `nodes`（本图百分比坐标）、`edges`（起点下标、终点下标、米数、代价系数）、每轴比例、障碍和 `directed: false`。每条边只存一次，两端均按双向展开，再应用当天的限行规则。南馆里程按摊宽和原图比例估算。

几何或拓扑变更时，图版本随内容变化。客户端分别校验各馆，版本不一致时不复用旧路线几何。缺少南馆时沿用 M32 的告警，保留南馆清单。M38 只改变规划内部的计算方式，路线请求和响应字段不变。
