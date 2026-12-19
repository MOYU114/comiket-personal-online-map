# M20 动线编辑 · 验收计划与现状核对

[方案单](requirements.md) · [设计](design.md) · [分期](roadmap.md)

## 规划阶段验证 · 2026-12-19

本轮共 22 个验收场景，覆盖 AC1～AC7。T19～T22 分别对应多选分组、路段锁、定向吸附和未走通道匹配。**功能场景均待实现后执行。** 以下保留原规划阶段的回归记录。后续在 `feat/m20-route-editor` 补充实现版本和实测结果，随实现一起提审。

| 版本 | `python3 -B -m unittest discover -s tests -v` | `node tests/test_js_router_parity.js` |
| --- | --- | --- |
| 原规划分支 `1977d72`，已同步主线 `9828032` | 165 项通过，0 失败 | 11 对路径、9 站、2019 米，一致 |
| 集成版本 `26969ae` | 165 项通过，0 失败 | 11 对路径、9 站、2019 米，一致 |

核对了文档链接、总索引、AC1～AC7 映射与 T1～T22 编号。独立试算按站序去重、剔除部分命中的锁链、分割连续组并过滤落单站。T19 的乱序样例得到三组，去掉 11 后只保留 3～5 和 17～18。原样例遇到 5→6→7 锁链时第一组只剩 3～4。空选、单选均无可排组。这五次试算只核对分组定义。

## 初版基线与路网试算

2026-12-19，原规划分支 `chore/plan-m20-route-editor`，实现基线 `7fe7655`。本轮没有修改应用。以下结果只反映现有程序和示例数据，M20 功能用例均待实现后验证。

| 命令或核对方法 | 结果 |
| --- | --- |
| `python3 -B -m unittest discover -s tests -v` | 原有 162 项通过，0 失败 |
| `node tests/test_js_router_parity.js` | 现有 Python / JS 一致，11 对路径、9 站、2019 米 |
| 用下方 T8 输入调用现有 M13 路网，独立核对拼接距离、障碍和摊区 | 原路、一个途经点、两个途经点三种情况均无图内障碍相交。探索选择器尚未实现 |

## T8 可复核样例 · 多走约 3 米能多经过一个摊区

用 C109 的 `data/booth_cells_C109.json` 和 `data/nav_graph_C109.json`。端点由 `backend.coords.resolve_booth_coords` 解析，起点为 `東1 シ-30a`，终点为 `東2 ス-30b`，同图 `e123`。依序经 P `(65.48, 31.23)`、Q `(65.97, 31.23)`，坐标为底图百分比。样例只比较这一段，没有其他行程覆盖上述摊区。

| 输入 | 估算步行 | 按下述初拟规则经过的摊区 |
| --- | ---: | --- |
| 直接寻路 | 42.403 m | 東1 ア、東2 ス |
| 经 P | 45.275 m | 東1 ア、東2 セ、東2 ス |
| 经 P、Q | 45.275 m | 同上。Q 已在经 P 的通道上，不应额外加距离 |

1. 按每对相邻点调用 `backend.router._find_nav_mesh_path`，拼接 `pts`，忽略重复点。逐段用 `_segment_hits_any_obstacle` 检查。用 `scale_x=2.93`、`scale_y=1.91` 将折线坐标差换算成米，累加欧氏长度，整段加一次现有 2 米修正。上述三位小数供复算比对，界面显示约 42 / 45 米。几何试算采用已取整坐标，和路由内部原始边长会有小量差异。
2. 用整格 `ab` 中心、格框与 `facing_aisle` 将正面挂接到 M13。此例只采计正对且无遮挡、投影距离不超过 4 米的平行通道。投影须落在实际走过的同方向通道段上（几何容差 0.01 底图单位），同馆同区按不同摊号去重，至少两格才算一处。绕行新增的是 `東2 セ` 的 23、24 号。距离阈值与格数均为试算假设，不能据此承诺现场视野。
3. 仅比较前两种走法。分别以原路和侧道作为当天已走记录，两次预期应优先选另一条有新通道的路线。侧道多走约 6.8%，该比例只用于说明距离差。插入共线点不增加探索收益。实际选择器与记录功能尚未实现。

<a id="lanes"></a>

## 可复核样例 · 在东馆图模拟单行

使用同一版 C109 `e123` 的节点 198 `(65.48, 25.03)` 和 199 `(65.48, 31.23)`。在内存里取 `backend.router._build_base_adj()` 的有向邻接项，用 Dijkstra 搜索，遍历时跳过表中指定方向。这里只算节点间路网边权之和，不含进出摊修正。未改底图或应用，**单行和封闭均为人为设定的测试条件**。

| 限制 | 下行 198 → 199 | 上行 199 → 198 |
| --- | --- | --- |
| 无 | 11.842 米直达 | 11.842 米直达 |
| 跳过 199 → 198 | 11.842 米直达 | 经 215、214 绕行 14.714 米 |
| 同时跳过两个方向 | 经 214、215 绕行 14.714 米 | 经 215、214 绕行 14.714 米 |

以上为独立试算结果。只在屏幕上交换左右两条示意线时仍须得到第一行。规则变化时缓存须给出对应行，不能复用反向距离。

## 待实现后验证的用例

| 编号 | 关联 | 操作与期望 |
| --- | --- | --- |
| T1 | AC1 | 从旧手排或热度建议进入，生成后拖动、按 ↑↓、在地图卡片改序、重置。确认前写入次数为零，回退一步与整份取消分别正确，重开仍是原版 |
| T2 | AC1、AC5 | 直接确认当前建议或保存混合草稿。双击确认仅写一次，保存失败保留草稿，过时预览不能覆盖后一次调整。切日、重载、切换用户后数据隔离 |
| T3 | AC2 | 十站中 5～8 依次为甲 B、乙 C、丙 S、丁 A。局部严格排序后为丙丁甲乙。第 4 与第 9 站不动，重算 4→丙、乙→9 和后续时间。再拖乙到甲前仍可确认 |
| T4 | AC2 | 分别对全天、首段、中段、末段运行四个按钮。验证空清单、单站、已买、锁定有向段、锁与等级冲突、连续两次不同范围操作。所有目标恰好一次 |
| T5 | AC3 | 三段共享同条通道，含同名画师和反向线。单选甲→乙，拖出两点再插入一点，移动、换序、删除、恢复最短，其他两段与站序不动。手机可点选完成 |
| T6 | AC3、AC5 | 墙内、摊位岛、底图外、断路、跨图和缺图均不穿墙吸附或伪造直线。跨图仍有换馆提示。有效多点路径校验折线连续、过点顺序、整段只计一次起步费用、目的站只排一次队 |
| T7 | AC5 | 甲乙同向相邻时换位置保留绕行。拆开、反转或删除端点时先列影响，返回保留原草稿，明确移除后撤销能恢复站序和整段所有点 |
| T8 | AC3、AC4 | 复现上方东馆例子，两次交换已走记录，优先推荐有新路的候选。两端不动，不增加摊位任务。展示额外距离与时间，推荐后仍能拖点、加点和锁段 |
| T9 | AC4 | 反复穿同一摊区、a/b 半格、隔墙、反向重走、零距离、无新路，均不虚增收益。无增益时保留草稿，告知原因。核对后续到达时间与迟到提示 |
| T10 | AC1、AC5 | 模拟 M5 建议、M16 保存权重、外部打卡、同步覆盖、旧版只有站序及版本冲突。不得后台改序或静默丢线，草稿不参与同步。外部合法更新不能被取消操作撤回 |
| T11 | AC3、AC5 | 网页与 Android 离线端对照三张底图，核对站序、折线、距离、到达时间与风险。确认后地图、回放、导航和现有导出一致。手机 375px 宽验证拖动、缩放、手势中断及点选替代操作 |
| T12 | AC5 | 拒绝跨用户、跨日、重复或缺失 ID，越界坐标和不合法图边。特殊字符按文本显示，外链及 CSP 规则不退化 |
| T13 | AC3、AC6 | 同一竖直通道先上后下，另有一段同向重叠。左行优先时左线向上、右线向下，切到右行优先后交换，横向箭头也跟着交换。转弯、缩放、窄道均不压摊。仅改选中画师对。视觉偏移不改距离、时间或覆盖，往返步行计两次，覆盖只一次 |
| T14 | AC2、AC4、AC6 | 复现上表。分别测试四个按钮、局部两端接线、手绘多点及同一通道 25% 和 75% 投影点的正反向。禁用方向不能借动态挂接、缓存或直线兜底通行。不可达时明确报出受阻段 |
| T15 | AC3、AC6 | 实体隔离带两侧各有摊位，须从合法路口换侧，途经点不可令行程中途掉头穿越隔离带。改其中一条通道的侧别，不影响其他通道。仅排队提示不能封闭整段 |
| T16 | AC1、AC5、AC6 | 仅某日某时段单行，局部调整使第 9 站到达时间跨进限制时段。核对下游重验、旧路线停止错误引导、预览和确认隔离、时段结束与离线旧资料提示。导航、导出、回放的版本与箭头一致 |
| T17 | AC1、AC2、AC7 | 无历史选择时默认左行。仅选第 5～8 站，切换右行后整图预览，检查选区外箭头同步、局部强制靠左和仅下行不变。撤销、取消不落库。只确认偏好后换馆、切日、重开均保留，原路线、版本、未固定状态与途经点不变，切用户隔离 |
| T18 | AC1、AC5、AC7 | 第 5～8 站生成探索路线并切换全局偏好，检查两种范围的差异提示。模拟一项失败或冲突，均不得部分写入。重试成功后核对导航、回放和新导出。局部限制结束自动恢复用户偏好。网页和离线端分别验证 |
| T19 | AC1、AC2 | 乱序勾选 18、3、4、12、5、11、10、17、4，去重得到 3～5、10～12、17～18。四种策略均不得跨组、跨空档连线或改变 6～9、13～16 的内部走法。去掉 11 后 10、12 各自跳过。检查边界修复、后续时间与整批撤销 |
| T20 | AC2、AC5 | 锁 A→B，整段移动后方向、通道和两拐点不变。追加锁 B→C 后三站整体移动。只选到一端时不扩选。测试插站、反转、重置、删端点、严格等级冲突、单独解锁、撤销、禁行与外部删除。任何路径均不静默解锁或替换走法 |
| T21 | AC3、AC5、AC6、AC7 | 进入改走法即见双向箭头。选 A→B，将线拖向旁道的上行泳道，核对吸附高亮、合法入弯和出弯。再加第二点，切左右行、缩放、锁定、确认、重开。物理边和方向保持。相邻反向线难区分时可点选方向。无解或中断时恢复原线 |
| T22 | AC2、AC4、AC6 | 仅走过一条 100 米边的前 40 米，反向经过整条最多新增 60 米。换侧、重复点和草稿预览不改历史。已走 100 米直达，另有 130 米合法新路，应允许推荐并提示多走 30 米。无实走记录时标明按计划避重，当前被替换的旧线不算已走。核对切日、用户隔离、离线和版本失效 |

实现提审时补记实际提交、执行命令、通过项数、新增回归及未覆盖项。文档门禁使用 `python3 scripts/agent_guard.py check-branch`、`python3 scripts/agent_guard.py check-spec specs/m20-route-editor`、`python3 scripts/agent_guard.py check-privacy` 和 `git diff --cached --check`。

## 2026-12-19 · 第 1～2 期独立基线实测

`feat/m20-route-editor` 从 `7b2aaa0919ca791ad57d00f2f1ecca49e3359c88` 开发，实测实现提交 `f5dbcced2f85a25b457a5e3f38cd159330f1be5d`。本记录仅对应 M20 本地基线，不含 M21 或集成分支。使用虚构清单、临时账号和临时 SQLite；Python 3.9.6、Node 22.18.0、Playwright 1.62.1。

| 命令 | 结果 |
| --- | --- |
| `python3 -B -m unittest discover -s tests -v` | 178 项通过，0 失败，35.206 秒。原有 165 项，加 `tests/test_m20_route_editor.py` 13 项（含 Node 离线与双端对照） |
| `node tests/test_js_router_parity.js` | `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2019` |
| `node tests/m20_browser.js`（需本机 Chrome，Playwright 可由 `NODE_PATH` 指定） | `1440px HTTP + SQLite OK`、`375px Capacitor bridge + SQLite OK`。脚本自启回环 HTTP 服务；移动视口模拟 Capacitor 插件，接真实 `node:sqlite`，拦截并检查无 `/api/` 请求 |
| `node --check` 逐个检查 `static/app.js`、`static/mobile.js`、`static/gps_nav.js`、`static/realtime_reroute_ui.js`、`static/core/*.js`、`tests/*m20*.js` | 全部通过 |
| `python3 -B scripts/agent_guard.py` 分别执行 `check-branch`、`check-spec specs/m20-route-editor`、`check-privacy`，另执行 `git diff --cached --check` | 实现和新增文件暂存后均通过 |

### 新增回归范围

| 场景 | 实测内容 |
| --- | --- |
| T1、T2 | 旧手排与建议、拖排、地图卡片和 ↑↓、重置、撤销、取消、乱序响应、重复确认、HTTP 503 后保留并重试。票种与入口切换保护、下午票 12:30、重开与跨日。Web 同版本并发仅一方成功，离线同驱动双 Provider 串行、版本冲突、写失败回滚 |
| T3、T4、T19 | 5～8 严格等级排序后再手排；三策略按站序去重分为 3～5、10～12、17～18，跳过孤站和空档，检查进出口、已买站、整批撤销。Python 与 JS 逐站比对站位、距离、预计到达时间和折线 |
| T7、T20（现有 M13 自动走法） | 有向链移动保留原走法，拒绝插站、反向、部分扩选与静默解锁；等级冲突保留原组。主动改日、改摊、改坐标、删除或批量移出受保护，外部删除、清空或走法失效后须显式解锁 |
| T10、T12 | 锁冲突 GPS 建议不采纳，打卡使旧稿过期；确认版拒绝旧 `route/order`、`reset_order`，旧表覆盖后保留计划并追加新站。检查 Markdown、失效阻断导出、预览不调度同步、跨用户/日、重复缺失 ID、越界、伪造走法、跨图锁和特殊字符显示 |
| T17（显示偏好） | 默认左行、横竖双向偏移、浏览器实测切侧改变 SVG 路径且撤销恢复。仅保存偏好不固定建议或改变路线版本，跨日重开、账号隔离、混合确认原子回滚 |

### 独立基线当时的边界与交接（最新结果见下节）

- 本次只覆盖第 1～2 期；后续期保留手绘泳道、途经点、局部靠侧与单行/禁行/时段、探索及实走记录。未按完整 T7、T17、T19、T20 或全部 AC 验收。多选用列表勾选与地图卡片，未实现起止站连续选择、地图拖动插入或单独的折叠底栏。
- 未跑 Android 真机或 APK、真实云同步及 M21 联合用例。Sheets/CSV 只交换清单和兼容站序，不同步锁与偏好。离线并发只测共享驱动，不代表多个独立连接或进程。
- 交接复核项：离线 `forceNew` 携带已有 ID 时可能绕过端点检查；旧手排无站序/锁变化时不能直接确认入口和票种；M16 权重变更叠加锁链及未显式传票种的预览需补联合验证。分期未完，后续提审标记 `spec_partial: true`。

## 2026-12-19 · 第 1～2 期与 M21 R1 联调

功能实现及回归 `949bf6c70e4f8945f60d2941dc2d995f50d793c1`，依赖 M21 R1 `d2718e7`。在 `test/integration` 基线 `caf2d27` 暂合，实测 Git 树 `080259d1edd89f2042f6f71b37c9b00d19d6d5a4`。与功能分支相比，仅评审目录不同。后续仅补齐设计、测试记录与独立评审单。用临时账号、虚构画师和社团、临时 SQLite、回环 HTTP，未使用真实清单。

| 命令（Node 22、Playwright 可通过 `NODE_PATH` 指定、本机 Chrome） | 功能分支 | 集成树 |
| --- | --- | --- |
| `M21_BROWSER=1 python3 -B -m unittest discover -s tests -q` | **260/260**，59.361 秒 | **260/260**，79.036 秒 |
| `node tests/m20_browser.js` | 1440px Web 与 375px 离线通过 | 两端通过，离线无 `/api/` 网络请求 |
| `node tests/test_js_router_parity.js` | 11 对路径、9 站、2019 米 | 相同 |
| `node --check` 逐个检查 `static/*.js`、`static/core/*.js`、`tests/*.js`；`python3 -B scripts/agent_guard.py` 分别执行 `check-branch`、`check-spec specs/m20-route-editor` 和 `check-privacy`；`git diff --cached --check` | 通过 | 通过 |

两次全量均零失败、零跳过。相对 M21 的 208 项，新增 52 项：动线与存储 19、编辑状态 9、分组成本 8、打卡与锁 5、导航 10、PDF 1。另行执行的 M20 浏览器用例不计入 260 项。

- **T1、T2、T10、T12、T17**：旧手排不换站也可确认入口和票种；单存偏好不固定当日。权重预览沿用原票种，保存不拆锁，跨日热度变化使过期草稿失效。离线 `forceNew` 携带已有 ID 不能绕过锁或版本检查。两端复跑 M21 无届次列旧库升级，原站序、清单、导出、编辑、删除保持可用，离线桥接还验证自动补 C109 后可移日和推送。
- **T3、T4、T19**：勾选与反向起止连选合并为 3～4、6～7 两组。对照高峰起止、半分钟取整、已买站之后的出口变化和不可达候选；无解组保留原序，其他组继续。地图卡片支持指定插入站位，手机地图草稿栏可折叠。
- **T7、T10、T20**：模拟锁与移日并发，锁端点改日失败仍保留表单，未锁站移日只追加到目标日末尾，重开核对两天站序、票种和锁。验证写失败原子回滚、越序打卡使锁失效、GPS 快捷打卡复核、临时建议从当前位置重建、还原和登出丢弃迟到定位。PDF 验证换侧后白边和路线均保持开放折线。
- **截图**：功能树以 `M20_SCREENSHOTS=specs/m20-route-editor/design node tests/m20_browser.js` 留证。[手机分组](design/groups-375.png) · [桌面分组](design/groups-1440.png) · [手机锁链](design/locked-375.png) · [桌面锁链](design/locked-1440.png) · [手机地图草稿栏](design/map-draft-375.png)。

**未覆盖**：离线验证为 Chrome 移动视口、模拟 Capacitor 插件与真实 `node:sqlite`，另有同库双连接测试，未测 Android 真机、APK、iPhone Safari、真实 GPS 或云同步。第 3～4 期的手绘、泳道、单行与局部规则、探索和实走记录尚未实现，本单 `spec_partial: true`，不代表完整 AC1～AC7 验收。

## 2026-12-19 · 第 3 期验收计划（P3-AC1～P3-AC6）

本期在 `feat/m20-editor-ui` 上实现，先补规格再写代码；`data/event_config.json` 不保留 `default_exits`、`exits`、`venue_connections`，出口与馆间连接归 `fix/hall-entrances`，待其合入 `main` 后 rebase 并调用其接口。只修改 scope=editor 文件与共享文档/测试；公共文件 `static/app.js`、`static/index.html`、`static/styles.css` 各不超过 120 行改动，编辑器逻辑放在 `static/core/manual_route_editor.js`、`static/core/route_editor_map.js`、`static/core/route_editor.js`、`static/core/route_editor_ui.js`、`static/core/route_plan.js`，样式放在新文件 `static/route_editor.css`。

| 编号 | 实测内容 |
| --- | --- |
| P3-AC1 | 点击「编辑动线」打开全屏弹窗，桌面左地图右侧栏、375px 手机地图在上侧栏为底部抽屉；主页面无编辑面板；保存、取消、关闭后地图与列表回原位且无报错。 |
| P3-AC2 | 地图与列表均可单选 A → B；从线段拖出途经点实时吸附并自动补直角拐弯；拖动已有途经点、删除单个途经点、恢复本段最短；手绘确认后重开仍保留；锁定段拦截修改；三策略只点击时生成初稿，切换左右行不重排站点。 |
| P3-AC3 | 勾选显示摊位格与编辑模式均渲染 Catalog 风格着色格并叠加动线；吸附点不落在摊位格内；用户摊位半格仍使用 Catalog 优先级配色。 |
| P3-AC4 | 每条过道只生成一次相邻区块假名（含侧道）；泳道标注左右（或上下）两侧区块；相邻区块间有灰色隔断格带。 |
| P3-AC5 | 底图默认透明度不遮路线与序号；规划设置滑块可调并写入本机，重开后保持，主地图与弹窗地图一致。 |
| P3-AC6 | 左行优先时竖直通道左线 ↑、右线 ↓，横向通道上线 →、下线 ←；切右行优先成对交换；不改变里程与站点顺序。 |

执行命令：`python3 -B -m unittest discover -s tests`（含不装 PyMuPDF 环境）、`node tests/m20_browser.js`（1440px 与 375px 实测）、`python3 scripts/agent_guard.py check-branch`、`check-spec specs/m20-route-editor`、`check-privacy`、`git diff --cached --check`。实测结果在实现完成后补记。

## 2026-12-19 · 第 3 期独立实测

实现提交 `c1e318a`（功能分支 `feat/m20-editor-ui`，基于 `origin/main` `51145e7`；前序提交 `06cb0de` 规格、`e262652` 实现、`09707f3` 实测截图、`c1e318a` 浏览器测试兼容分馆面板隐藏起点下拉）。使用虚构清单、临时账号与临时 SQLite；未使用真实数据。环境：Python 3.13.12、Node 22.22.2、Playwright 1.62.1（本机 Chrome，`playwright` 安装在临时目录并通过 `NODE_PATH` 指定）。

| 命令 | 结果 |
| --- | --- |
| `python3 -B -m unittest discover -s tests`（功能分支，不装 PyMuPDF） | **264 项通过，0 失败，8 跳过**（PDF 依赖测试按设计跳过） |
| `PYTHONPATH=/tmp/pymupdf python3 -B -m unittest discover -s tests`（功能分支，装 PyMuPDF） | **264 项通过，0 失败，1 跳过** |
| `NODE_PATH=… node tests/m20_browser.js`（功能分支） | `1440px HTTP + SQLite OK`、`375px Capacitor bridge + SQLite OK`、`1440px phase3 modal/lanes/waypoint/opacity OK`、`375px phase3 modal/lanes/waypoint/opacity OK`；离线端无 `/api/` 请求 |
| `python3 -B -m unittest discover -s tests`（`test/integration` 暂合树 `39a6171`，含 hall 修复 `2101a1c` 与 M17 PWA，不装 PyMuPDF） | **296 项通过，0 失败，9 跳过** |
| `NODE_PATH=… node tests/m20_browser.js`（`test/integration` 暂合树） | 同上四项全部 OK（关闭浏览器后服务端断开日志属正常退出噪声） |
| `node --check` 检查 `static/app.js`、`static/core/manual_route_editor.js`、`static/core/route_editor_map.js`、`static/core/route_editor_ui.js`、`static/core/route_editor.js`、`static/core/route_plan.js`、`tests/m20_browser.js`、`tests/test_m20_phase3.js` | 全部通过 |
| `python3 -B scripts/agent_guard.py check-branch` / `check-spec specs/m20-route-editor` / `check-privacy` | 全部 OK |
| 公共文件改动行数（相对 `origin/main`） | `static/app.js` 8 行、`static/index.html` 31 行、`static/styles.css` 0 行（均 ≤120）；样式全部位于新文件 `static/route_editor.css` |
| scope 核对 | 未修改 `data/event_config.json`、`backend/router.py`、`static/core/router.js`、`static/core/map_viewport.js`、`static/core/data_provider.js`；新增/修改均在 editor scope 与共享 docs/tests/specs |

**与 venue / test/integration 的关系**：功能分支按 `origin/main` `51145e7` 切出，不包含 `fix/hall-entrances` 的实现；`test/integration` 当前已合入 hall 修复（`2101a1c`）与 M17 PWA。暂合时仅在 `static/index.html` 的 CSS 引用处做最小冲突合并（同时保留 `offline.css`、`hall_entrances.css` 与 `route_editor.css`），并在 `route_editor_map.js` 中跳过 `route-exit-seg`，避免把 venue 出口段误当可编辑站段；`m20_browser.js` 的起点选择改为派发 `change` 事件以兼容 hall 面板隐藏 `#entrySelect`。按主管指示不等 venue 合入 main 先提审；后续 M20 第 3 期与 hall 修复哪边后合入 `main`，由哪边 rebase 处理。

### 新增回归覆盖

- **P3-AC1**：桌面 1440px 全屏弹窗地图在左（1050px）、草稿栏在右（390px）；375px 地图在上、草稿栏为 46dvh 底部抽屉并可折叠；主页面占位恢复；取消、保存、关闭按钮与 Esc 均关闭弹窗并恢复地图。
- **P3-AC2**：地图与列表均可单选 A → B；从选中线段拖出途经点实时预览、松手写入草稿；自动补直角拐弯；拖动圆点移动；逐点删除与恢复本段最短；手绘确认后重开保留（离线与在线）；锁定段拦截改线；三策略只点击时生成初稿。
- **P3-AC3**：弹窗与主地图勾选「显示摊位格」时按区块渲染 Catalog 风格着色格（`editor-cell-block`），插入在摊位半格层与动线层下方；吸附拒绝落进摊位格内部；用户摊位仍由 Catalog 半格色与序号覆盖。
- **P3-AC4**：`manual_route_editor.js` 以格子级邻接为每条泳道两侧各生成一次区块假名（侧道含 `ユ` 等），同区块不重复；地图叠加 `.lane-block-label` 左右/上下区块与 `.block-separator` 灰色隔断格带。
- **P3-AC5**：底图默认 `opacity=0.55`；「规划设置」滑块调整后实时生效并写入 `localStorage`，刷新保持；主地图与弹窗地图共用。
- **P3-AC6**：编辑模式先画双向分线：左行优先竖直通道左线 ↑、右线 ↓，横向通道上线 →、下线 ←；切右行优先后成对交换，站点顺序不变；单行/封路/隔离带未在本期实现。
- **后端/离线一致性**：`tests/test_m20_phase3.py` 与 `tests/test_m20_phase3.js` 校验 `manual_paths`/`waypoints` 预览、确认、重开保留、清空恢复、直角折线与途经点校验，Python 与离线 Provider 同构。

### 截图

[桌面编辑弹窗](design/phase3-modal-1440.png) · [手机底部抽屉](design/phase3-modal-375.png) · [手机分组](design/groups-375.png) · [桌面锁链](design/locked-1440.png)

**边界**：venue 的入口/出口、馆间连接、单行、封路、隔离带与局部靠侧不在本期实现，均由 venue 提供；本记录的功能分支基于 `51145e7`，暂合集成结果见上表。M20 第 4 期（探索优先、实走记录等）未做，评审单标记 `spec_partial: true`。

## 2026-12-19 · 第 3 期 R1～R3 修复实测（rebase 到最新 main）

按 Claude R1 评审的必须修改项，在 `feat/m20-editor-ui` 上先 rebase 到 `origin/main` `942e994`（已含 `fix/hall-entrances` 合入 `14468a6`），仅 `static/index.html` 的 CSS 引用处冲突，同时保留 `hall_entrances.css` 与 `route_editor.css`。以下记录对应该修复提交（评审单 `reviewed_commit`），使用虚构清单、临时账号与临时 SQLite；未使用真实数据。环境：Python 3.13.12、Node 22.22.2、Playwright 1.62.1（本机 Chrome，`NODE_PATH` 指向临时安装的 `playwright`）。

| 命令 | 结果 |
| --- | --- |
| `python3 -B -m unittest discover -s tests`（不装 PyMuPDF） | **291 项通过，0 失败，9 跳过** |
| `PYTHONPATH=/tmp/pymupdf python3 -B -m unittest discover -s tests`（装 PyMuPDF） | **291 项通过，0 失败，1 跳过** |
| `node tests/m20_browser.js` | `1440px HTTP + SQLite OK`、`375px Capacitor bridge + SQLite OK`、`1440px phase3 modal/lanes/waypoint/opacity OK`、`375px phase3 modal/lanes/waypoint/opacity OK`；离线端无 `/api/` 请求 |
| `node tests/test_js_router_parity.js` | `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2152` |
| `node --check` 检查 `static/app.js`、`static/core/manual_route_editor.js`、`static/core/route_editor_map.js`、`static/core/route_editor_ui.js`、`static/core/route_editor.js`、`static/core/route_plan.js`、`tests/m20_browser.js`、`tests/test_m20_phase3.js` | 全部通过 |
| `python3 -B scripts/agent_guard.py check-branch` / `check-spec specs/m20-route-editor` / `check-privacy` | 全部 OK |
| 公共文件改动行数（相对 `origin/main`） | `static/app.js` +5/-3（8 行）、`static/index.html` +31、`static/styles.css` 0 行（均 ≤120） |

### R1 · 途经点走 M13 路网最短路，不再直角硬连穿摊

- `manual_route_editor.js` 的 `buildPath` 改用 `ComiketRouter.traceLeg`（即 `_find_nav_mesh_path`）依次求「起点 → 各途经点 → 终点」的 M13 最短路并拼接；`snapPoint` 在合并泳道无候选时回退投影到真实 M13 边（容差 6），仍失败的自由点直接拒绝，避免产生 `axis: free` 的途经点。只做短距离附着回折的去尖刺，保留真实绕行折返。
- `backend/route_plan._manual_paths` 与 `static/core/route_plan.manualPaths` 不再信任客户端 `pts`：按 `waypoints` 重新生成规范 `pts`（2～64 点、2 位小数），逐段用障碍矩形（覆盖全部官方摊位格）的 Liang–Barsky 校验不进入摊位格内部，并校验途经点落在可走泳道上且位于规范折线上。任意斜穿摊位的提交返回 400「手动路径穿过摊位格内部」。
- 新增回归：`tests/test_m20_phase3.py` 用 Liang–Barsky 对 300 个随机吸附途经点生成路径做摊位格相交检查（≥200 次有效样本，0 次穿格），并核对路径确实经过吸附点、绕行确实更长；`tests/m20_browser.js` 在 1440px 与 375px 拖动后用浏览器内已加载的官方摊位格断言拖出的路径不穿格且经过途经点；`tests/test_m20_phase3.py` 另核对服务端重新生成的规范路径逐段不与障碍相交。

### R2 · 按路口/区块边界切分过道段，两侧各标一次

- `blockLabelsForLanes` 改为格子级邻接（不再用区块外接矩形）、按垂直路口与区块边界把泳道切为过道段，每段用最大重叠/最小间距挑出两侧各一个相邻区块并标一次；同泳道内相同区块对去重。横贯三馆的横向通道因此上下两侧都有标签，`h:65.35` 因位于场馆边缘只有上侧有相邻区块（符合实际）。
- 新增回归：e123 / e7 / w12 的每个 `hall:block` 都出现在至少一个过道标签里（0 漏标）；每条横向长通道的标签数量与不同区块数均达阈值、除 `h:65.35` 外都有两侧标签；浏览器 1440px/375px 断言 `.block-kana-label` ≥100、横向泳道两侧都有标签、覆盖 ≥30 个区块。

### R3 · 手绘绕行重算里程、时间与后续到达

- `_apply_manual_paths` / `applyManualPaths` 按规范 `pts` 的加权长度（`scale_x` / `scale_y` + 路由器同样的 2 m 修正）重算本段 `leg_meters`，按出发时刻的行走速度重算 `leg_mins`，顺序推移所有后续 `eta_min` / `eta_str` / `leave_min` / `leave_str`，按到达时刻重算排队分档，并同步 `total_meters` / `total_walk_mins` / `total_queue_mins` / `total_mins` / `finish_clock`。Python 与离线 Provider 同构。
- 样例（虚构清单）：第 1→2 站由 9 m / 0.5 min 绕行变为 223 m / 4.1 min，到达 10:41 → 10:45，全天 346 → 560 m、282 → 289 min、结束 15:12 → 15:19；清除手绘后全部回到原值。
- 新增回归：`tests/test_m20_phase3.py` 与 `tests/test_m20_phase3.js` 分别断言后端/离线 Provider 绕行后 `leg_meters` / `leg_mins` / `eta_min` / `total_meters` / `total_mins` / `finish_clock` 增加、恢复最短后逐项回到原值；`tests/m20_browser.js` 断言草稿条从 `+0 m` 变为 `+N m`，恢复最短后回到 `+0 m`；`tests/test_m20_phase3.js` 断言离线规范 `pts` 与浏览器编辑器 `buildPath` 完全一致。

### 不阻塞建议一并处理

- 规划设置的底图透明度滑块在点「取消」时还原为打开前的值（含 `localStorage` 与地图重绘）；关闭（×）或保存保留调整。浏览器测试新增 1440px/375px 的取消还原与刷新持久化断言。
- 后端 `_draft` 去掉 `strategy: "explore"` 兼容别名，`smart` / `strict` / `shortest` 三端一致；`tests/test_m20_phase3.py` 新增 `explore` 被拒断言。
- 入口 → 第 1 站不能手绘、探索优先留到第 4 期、吸附失败的自由点被拒绝等边界已写入 `requirements.md` / `design.md`。

**边界**：未修改 `data/event_config.json`、`backend/router.py`、`static/core/router.js`、`static/core/map_viewport.js`、`static/core/data_provider.js`；venue 的入口/出口/馆间连接与单行、封路、隔离带、局部靠侧仍归 `fix/hall-entrances`（已随 `942e994` 进入 main，编辑模块只读取其路线结果）。M20 第 4 期（探索优先、实走记录等）未做，`spec_partial: true` 不变。

## 2026-12-19 · 第 3 期第 2 轮评审 R4 修复实测（feat/m20-editor-ui，不推 main）

在 `571c93a` 之后继续在 `feat/m20-editor-ui` 修复第 2 轮评审 R4（R1～R3 已通过）。仍使用虚构清单（`tests/test_m20_route_editor.py` 的 `sample()`）、临时账号与临时 SQLite / 内存 SQLite；未使用真实数据。环境：Python 3.13.12、Node 22.22.2、Playwright 1.62.1（本机 Chrome，`NODE_PATH` 指向临时安装的 `playwright`）。

| 命令 | 结果 |
| --- | --- |
| `python3 -B -S -m unittest discover -s tests`（不装 PyMuPDF，跳过 site-packages） | **295 项通过，0 失败，9 跳过** |
| `python3 -B -m unittest discover -s tests` / `PYTHONPATH=/tmp/pymupdf ...`（装 PyMuPDF） | **295 项通过，0 失败，1 跳过** |
| `python3 -B -m unittest tests.test_m20_phase3 -v` | 10 项通过（其中 4 项为本轮新增 R4 后端/离线回归） |
| `node tests/test_m20_phase3.js`（由 Python 测试以虚构清单喂入） | `M20_PHASE3_OFFLINE_OK`（新增 4 组 R4 离线场景） |
| `NODE_PATH=/tmp/pw/node_modules node tests/m20_browser.js` | `1440px HTTP + SQLite OK`、`375px Capacitor bridge + SQLite OK`、`1440px phase3 .../opacity OK`、`375px .../opacity OK`；新增 1440px 的「确认手绘 → 删除端点 → 刷新 → GET 200 → 编辑动线可进入」断言；离线端无 `/api/` 请求 |
| `node tests/test_js_router_parity.js` | `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2152` |
| `node --check` 8 个改动 JS、`ast.parse` 3 个改动 Python | 全部通过 |
| `python3 -B scripts/agent_guard.py check-branch` / `check-spec specs/m20-route-editor` / `check-privacy` | 全部 OK |
| 公共/hub 文件改动行数（相对 `origin/main`） | `static/app.js` 8、`static/index.html` 31、`backend/db.py` 29，合计 68 行（≤120） |

### R4 · 已保存手绘段失效不再拖垮整天

- **读取容错**：`backend/route_plan.py` 的 `_manual_paths` 拆出 `_manual_path_item`，新增 `dropped=` 容错参数；`_read` 用它逐段重建已存方案，失效段单独丢弃（该段 `corridor_pts` 保持路由器自动最短）、记入 `edit.invalid_manual_paths`，并追加 `code: invalid_manual_path`、含「第 N 段」的告警。预览/确认时客户端显式提交的 `manual_paths` 仍走严格校验。离线 `static/core/route_plan.js` 的 `manualPathItem` / `manualPaths(..., dropped)` 与 `read` 同构，`route.edit` 同步返回 `invalid_manual_paths`；`draft` 两端均清空该字段。
- **成员关系变更清理**：`backend/db.py` 新增 `_prune_route_paths`，在 `_update_route_membership`（删除 / 改日期 / 设 NONE）的站序重写之后、`delete_user_booth` 与 `batch_update_user_booths`（clear_day / remove_from_route / 批量 NONE）中按 `pair` 删掉涉及该摊位的 `manual_paths` 并递增 `revision`；离线侧不改 `data_provider.js`，在 `route_plan.js` 的 `protect` 中修剪 `sync_meta` 里的当天方案，由既有 `checkEndpoint` / `deleteBooth` / `batchUpdateBooths` 调用链触发。
- **新增回归**：`tests/test_m20_phase3.py` 新增 4 项——删除端点、改到第 3 天、设 NONE + 批量 `remove_from_route`、已存方案被改坏（途经点或 `pts` 失效，模拟路网升级导致重新生成失败）；每项断言 `read_route`、`read_route(export=True)`、`export_routes`、`edit_route` 预览都不抛错，失效段回到自动最短且与 `edit.invalid_manual_paths` / 告警一致，改坏的已存数据若由客户端显式提交仍被拒绝。`tests/test_m20_phase3.js` 新增同样的删除 / 移日 / NONE（含批量）/ 已存方案失效四组离线场景，断言 `planRoute`、`exportMarkdown`、`previewRoute` 均可用。`tests/m20_browser.js` 新增 1440px 浏览器复现链：选未锁定段拖出途经点并确认 → DELETE 端点摊位 → 刷新 → `GET /api/route?day=1` 为 200、`manual_paths` 为 0 → 点「编辑动线」弹窗可打开。

**边界**：未修改 `data/event_config.json`、`backend/router.py`、`static/core/router.js`、`static/core/map_viewport.js`、`static/core/data_provider.js`；venue 的入口/出口与单行、封路仍归 hall 修复。M20 第 4 期（探索优先等）未做，`spec_partial: true` 不变。

### 浏览器回归选择器修正（R4）

R4 浏览器回归在编辑弹窗仍保持打开时，使用强制点击编辑页外的站点选择框，避免弹窗遮挡造成测试自身误报；完整 `tests/m20_browser.js` 四个场景均通过。该修正只影响测试稳定性，不改变产品代码。
