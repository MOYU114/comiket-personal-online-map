# 分馆入口测试计划与调研记录

## 调研实测（修复前）

基线 `origin/main` 的 `7fe7655257b0ee515bc794dcc6376d0efea0fb7b`。在临时目录用 `git archive` 提取该版本的 `backend` 路由/坐标模块、`static/core` 对应 JS 模块和 C109 配置、摊位、路网数据。只使用合成摊位记录。下列结果不代表修复已完成，也不证明某门对观众开放。

**三组缺陷均复现**。用 `resolve_booth_coords` 生成唯一目标，`priority=A`，未买，`smart`、`early`，分别执行 Python `plan_route` 与 JS `planRoute`。两端均返回 `cross_hall=true`、`corridor_pts=null`，没有目标图首段。

| 天 | 全天起点 | 唯一目标 | 当前 `leg_meters / leg_mins` |
| --- | --- | --- | --- |
| 2 | `e1_galleria` | 東7 W-48a | 280 / 7 |
| 3 | `e7_south` | 西1 む-52a | 650 / 15 |
| 3 | `e7_south` | 西2 い-52b | 650 / 15 |

**几何试走 11/11 通过**。按[门位表](design/entrances.md)的 `ax/ay` 构造同图起点，用 Python `_find_nav_mesh_path` 直接查 M13 图，逐线段调用 `_segment_hits_any_obstacle`，再对同一起终点运行 JS `setNavGraph` 和 `findCorridorPath`。六个目标均为精准摊位，11 条非空路径和模型障碍相交次数为 0。两端米数、点数均相同，每轴坐标差不超过 0.01 个百分点。仅覆盖样本，未验证门外至起步点的通行权限。

| 参考点，按列出顺序 | 目标 | 模型米数 | 折线点数 |
| --- | --- | --- | --- |
| E1a / E1b | 東1 イ-01a | 37 / 58 | 4 / 4 |
| E2a / E2b | 東2 ス-30b | 101 / 123 | 7 / 5 |
| E3a / E3b | 東3 ユ-52b | 61 / 40 | 5 / 4 |
| E7a | 東7 W-48a | 20 | 5 |
| W1a / W1b | 西1 む-52a | 138 / 91 | 7 / 5 |
| W2a / W2b | 西2 い-52b | 134 / 86 | 8 / 5 |

## 修复分支联调记录（2026-12-19）

`fix/hall-entrances` 基于 `51145e7`，已完成本地实现与全量回归；最终提交 SHA 在提交后回填。以下结果来自修复分支工作树，尚未覆盖 `test/integration` 分支和手机实机。

| 命令 | 本地结果 | 覆盖与限制 |
| --- | --- | --- |
| `python3 -B -m unittest discover -s tests -p 'test_hall_*.py'` | 25/25 | `test_hall_routing.py`（18）和 `test_hall_api.py`（7）；合成/正式门位、未核实手选与自动优先级、跨馆首尾段、HTTP/离线临时重算与导出通过 |
| `python3 -B -m unittest discover -s tests -p 'test_nav_mesh_routing.py'` | 9/9 | M13 挂接、避障、性能、图缺失和公开路网接口 |
| `node tests/test_js_router_parity.js` | 通过 | 11 对路径，9 站，共 2019 m |
| `python3 -B -m unittest discover -s tests -p 'test_m3_android_offline.py'` | 4/4 | 新入口模块纳入 Android 资产同步、语法与隐私检查 |
| `python3 -B -m unittest discover -s tests -p 'test_m20_*.py'` | 51/51 | M20 编辑器、HTTP 预览/确认、票种恢复、临时入口选择与离线同构通过 |
| `node tests/test_m20_route_editor.js` | 通过 | 默认虚构摊位样本覆盖入口、馆内点、锁链、偏好、改日与失效入口 |
| `python3 -B -m unittest discover -s tests -p 'test_m21_offline.py'` | 17/17 | M21 离线展位与跨日编辑回归通过 |
| `python3 -B -m unittest discover -s tests -q` | 285 项通过（跳过 9 项可选依赖/环境条件；0 失败） | 全量 Python 回归；另执行 `node --check`、`git diff --check`、`check-privacy`、`check-spec`、`node tests/test_js_router_parity.js`（11 对路径、9 站、2152 m）和 `node tests/test_m20_route_editor.js` |

### 出口与持久化补充回归（2026-12-19）

- **路由与对照**　`tests/test_hall_routing.py::test_exit_selection_auto_manual_and_fail_closed` 用合成 `out` 门覆盖：自动推荐最近可用出口、手选较远出口、`out` / `out-near` 标记与 `exit_pts`、出口步行计入总里程/总时长/结束时间、仅入向/未核实/缺 ID/额外字段/错误键/跨日/无目标/关闭时段拒绝；`None` 出口模式保留路线且不生成路径。Python 与 JS 对照包含 `visit_ends` / `visitEnds` 所有字段。
- **导出与接口**　`tests/test_hall_api.py` 增加 `visit_ends` 在 `/api/route`、`/api/route/order`、`/api/export/markdown` 的 400 校验与不篡改摊位；离线/Web Provider 请求体回传 `visit_ends` 与 `visit_ends_by_day`。合成配置下 `generate_markdown` 输出「本次出馆」与非空出口 ID，PDF 源码路径输出出口折线、出口标记与文字行（本机未安装 PyMuPDF 时仅跳过 PDF 实测）。
- **交互与刷新**　控制器按日保存 `starts` / `ends` / `orders` 到 `comiket:hall-visits:v1:<event>:<user>`；刷新时经 `exportOptions` 与 Provider 包装重新代入 `visit_starts` / `visit_ends` / `ordered_ids`，遇 400 降级并逐项保留有效选择。面板与地图均支持出口清单、`○ 可选出口` / `✓ 本次出口`、`本次出馆`、`用于本次出馆`、`恢复自动出口`、`.hall-exit` 方形门标与虚线预览。浏览器实机交互与刷新仍需 Playwright/手机人工复核。

### 正式门位与未核实放宽回归（2026-12-19）

- **正式配置**　`tests/test_hall_api.py::test_verified_doors_config_and_available_entrances_exits` 校验 `data/event_config.json` 的 11 个门位全部 `direction: both`、`status: verified`、`days: [1,2,3]`、`windows: [[0,330]]`、evidence 为「Big Sight 官方总图 + C109 会场图，进出共用门」、坐标齐全且不包含 `e1_wall`；实测第 2 天東7路线自动采用 `E7a` 出入口。
- **放宽规则**　`tests/test_hall_routing.py::test_unverified_entrance_allowed_manually_auto_prefers_verified` 与 `test_exit_selection_auto_manual_and_fail_closed` 覆盖：未核实入口/出口允许手选并返回 `status: unverified`、候选/原因/界面/导出标「未核实」；自动排序优先已核实门；关闭时段、方向不符、不可达、缺 ID/未知键仍返回 400。`tests/test_m20_route_editor.js` 更新未核实入口可手动确认并返回状态；离线 Markdown 允许出馆行插入。
- **同步验证**　Python/JS 对照包含新增 `status` 与放宽后的候选顺序；`node tests/test_js_router_parity.js` 在正式配置下通过（11 对路径、9 站、2152 m）；`node tests/test_m20_route_editor.js` 通过。界面和导出「未核实」标记静态检查通过，手机实测仍待补录。

### 新增回归与验收边界

- **T03–T08**　合成允许时段下，東7 样例从门内起步，换馆 280 m / 7 分钟加首段 20 m / 0.5 分钟，合计 300 m / 7.5 分钟。西1 首摊自动选 91 m，手选另一门后为 138 m，西2 首摊为 86 m。另测半开时段、方向、重访、失效键、不可达点、峰时、排队及待定时间恢复。以上数值均为模型结果。
- **T08–T10**　临时数据库与合成清单覆盖未登录、错误来源、非本人或重复 ID、跨图点、请求体传参及只读重算。自选点 `start_min=65` 时换馆为零，首站 `eta_min=65.5`。复核 Markdown 不含原始坐标、PDF 目标图标记、模拟 SQLite Provider、GPS 临时优先级和 M20 `edit` 元数据。仍需检查真实断网、回放和手机实机行为。
- **T01–T02、T11–T14**　合成四门仅验证候选筛选、未核实手选标记与自动优先级；真实交互仍需手机复核。C109 配置中 `e123` 六点、`e7` 一点、`w12` 四点已对照 Big Sight 官方总图与 C109 会场图更新为 `verified`、`direction: both`、`days: [1,2,3]`、`windows: [[0,330]]`，可用门为 **11/11**，东1–3上沿外墙卷帘门不加入。路网可达不等于现场实测通行，现场仍以引导为准。

## 验收矩阵

区分合成规则测试和真实配置核对。正例提供明确允许时段，另用同一门的禁用配置做反例。真实配置逐项附官方依据或保留待核实，不能用合成配置替代。

| 用例 | 关联 | 输入和断言 |
| --- | --- | --- |
| T01 | AC1、AC2 | 第 1 天查看東7和西馆，第 2、3 天查看東2、東3。三张图均有相应到访入口面板，不能因旧 `days` 隐藏整馆。列表仅含本图合规门，日文地标与图钉对应。 |
| T02 | AC2 | 早鸟东票 11:59 / 12:00、午前两处候场、午后西侧验票后去東7。验票提示按 JST 改变，票面未选不代猜。区分场内绕行与离场再入。 |
| T03 | AC2、AC5 | 禁用 `e1_wall`、東7反向 ▼、西馆下方朝外箭头和外圈装卸门。未核实门可手选并标「未核实」，自动推荐优先已核实门；传入未知、错误届次、方向不符、关闭或过期 ID 时不能绕过校验；预计到门正好过截止时间时重选或提示。 |
| T04 | AC1、AC2 | 同一 `e123` 首摊，分别从西区与東7来，优先東1端与東3端。优先门停用时改用同图有证据的门。西区按 `hall` 与可走距离选择，效果可用 W1a/W1b 或 W2a/W2b 的试走样本核查。 |
| T05 | AC3 | 总览、标签、搜索和回放切图往返，选择、取消、确认、恢复自动。`e123 → e7 → e123` 后一次改门不改第一次；改变首摊、换日、换用户、清除目标、快速连选均无串用。 |
| T06 | AC4 | 重跑三组缺陷样本。使用已核准的测试门，路线从内侧点抵达摊位过道，保留跨馆文案。核对[设计算例](design.md)的 300 m / 7.5 分钟、到门时步速、峰值只计一次、队列和后续 ETA。普通同图跨厅不另收换馆时间。 |
| T07 | AC3、AC5 | 已到室内点选后不回拨到 10:30，不回走，不重复计时。点在中庭禁区、墙、摊位、图外、不可达分量或非法数值均拒绝；无路网时不画假线。空馆没有虚构站次。 |
| T08 | AC4、AC6 | 逐个已启用门验证站立点在可走边界内、首段逐线段无碰撞。对比在线与断网的自动、手选、自定义顺序和重新评分，校验门 ID、顺序、米数、时间、标志和折线（每轴差 ≤ 0.01）。 |
| T09 | AC1、AC6 | 手机窄屏、键盘及读屏可辨别同厅门。起点选择不触发 M15 加摊或框选。M5 临时重算和恢复、M9 回放、M11 PDF、Markdown、M16 预览均保持本次门位；其他届次无 C109 门数据泄漏。 |
| T10 | AC1、AC6 | 门名含特殊字符时为纯文本，不新增内联事件，拒绝非 HTTP(S) 外链。自选坐标不进地址栏和日志，其他用户的摊位 ID 不可改变到访。 |
| T11 | AC2、AC5、AC7 | 用合成规则允许西馆四处中庭门。无选门、无目标、无路线、清单收起时打开 `w12`，四个灰色空心门标可点，点开有地标但无路径。切换路线开关不影响门标。逐一禁用后灰标数递减，全部禁用时提示待定位。切至 `e123`、`e7` 仅出现本图合规门，门组和全天起点不重复。 |
| T12 | AC3、AC4、AC7、AC8 | 沿用四门场景并添加一个首摊。已采用的自动门为绿色带勾，其余三灰。清单收起时直接点另一灰标，仅新增一条无碰撞虚线，正式实线、顺序和 ETA 不变。取消恢复；确认后新门转绿、原门回灰，虚线消失，实线、里程、时间与新门一致。 |
| T13 | AC1、AC6、AC7、AC8 | 在线与断网分别用手机缩放、平移、点图与清单交替预览。门标贴合门槛，能区分相邻门且不触发 M15；快速换门、切图、取消后旧预览不得回显。关路线只隐藏线，禁行或不可达的门不出现可选灰标和预览线；未核实门可选并标「未核实」。 |
| T14 | AC3、AC6 | M20 锁链及左右行偏好、确认动线预览和取消、M21 首摊移日、重排变更来向与首摊。两端核对未受影响的到访不丢失，失效选择不串用，切用户不复用，失效锁不可绕过。 |

## 执行命令与记录要求

本轮分支、规格四件套、隐私和差异空白检查均通过；提交后需对包含新文件的版本再次执行门禁。

```bash
python3 -B scripts/agent_guard.py check-branch
python3 -B scripts/agent_guard.py check-spec specs/fix-hall-entrances
python3 -B scripts/agent_guard.py check-privacy
git diff --check HEAD
```

后续几何复核、集成回归和实机验收命令如下；本地全量测试已完成。

```bash
python3 scripts/build_nav_graph.py --event C109 --verify --out /tmp/comiket-entrances-check.json
python3 -m unittest discover -s tests -p 'test_nav_mesh_routing.py'
node tests/test_js_router_parity.js
python3 -m unittest discover -s tests
```

若更改门位需重建并核对正式 `data/nav_graph_C109.json`、移动端资产和叠图。临时 `--out` 文件只用于验证构建，运行时不自动读取。提审与每轮修复均补记修复分支 SHA、集成基线、命令、用例通过/失败数、实机结果、开放门证据及仍未核实项。
