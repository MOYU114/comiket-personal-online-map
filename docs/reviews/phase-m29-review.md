---
phase: phase-m29
specs:
  - specs/m29-path-edit-waypoints
branch: test/integration
reviewed_commit: ecd0f5fa48daa27c15d7a947645d3deeb47e1f0a
scope: editor
scope_exempt: "backend/router.py, static/core/router.js, backend/exporter.py, backend/pdf_exporter.py, static/core/data_provider.js"
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: workbuddy-review
implementer: workbuddy
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T02:16:24+08:00
review_override: "jing 2026-12-20T02:16:24+08:00 (owner override, no Claude approval; status was FIXED_READY_FOR_REVERIFY)"
---

# M29 动线自由编辑与自定义途经点

## 独立代审 · Round 2 · WorkBuddy（受委托接手）

**R1 技术复审通过，首审阻塞项关闭。两条附带建议均已验证，本轮未发现新增阻塞项。** 结论绑定特性 `ecd0f5fa48daa27c15d7a947645d3deeb47e1f0a`，修复实现 `361ca1b`。保留待正式签发状态和主管 PENDING。

- 核实 [特性 CI 50521592189](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50521592189) 和 [集成 0cfab74 CI 50521956395](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50521956395) 各两项 verify 成功。两端规划器、编辑逻辑与 M29 专项用例在上述提交中一致。隔离复跑 `check-spec` 成功、`python3 -m unittest -v tests.test_m29_waypoints` 7/7 通过。
- 审查 Python 和 JS 实现：已验证的路径和停留进入确定站序后的逐站计时，后续步行、排队、出馆及预警使用更新后的时刻。原四站样例独立补测停留 0、9、10、11、25、74、75、76、90、1440 分钟。Python 预览、确认、重开及导出读取均一致；离线 SQLite 确认重开逐项对照、Markdown 结束时间均通过。
- 末段 181 米，按第 3 站离开时刻单独校验步速：第 24.0→25.0 分钟由 3.3 变 6.5 分钟，第 89.4→90.4 分钟由 6.5 变 4.3 分钟。停留 25 分钟时第 3 站离开为第 40.4 分钟，末站 11:17 到达，排队显示 5 分钟，出馆 1.4 分钟，11:23 结束。原低估 3.2 分钟问题已消除。
- 另测壁摊样例：停留 0→180 分钟，末站到达 10:50→13:49，偏晚标记和 `late_sellout` 提醒随之更新。手动拆段会提示先移段或删除，失败后重读原途经点仍在；1440 分钟停留结束显示“第2天 10:52”。本轮为计时与数据路径复审，未重复真机交互或全量测试。

## 开发方回复 · R1 已修复，申请复审

修复实现 `361ca1bf4c32d3fae6650cb1e1352ad42a047c3e`，复审特性 `ecd0f5fa48daa27c15d7a947645d3deeb47e1f0a`，已同步主线 `2d23baa`。本轮越界说明：backend/router.py 与 static/core/router.js 在最终站序确定后接收已校验走法和停留，复用原步速、原始排队、迟到预警、出馆和总耗时模拟。移除两端事后平移 ETA 和从显示值反推排队的逻辑。未改选路策略和性能门槛。

- 四站 181 米末段：0 分钟停留 3.3 分钟；停留 25 分钟后 6.5 分钟，末站 11:17 到达、11:23 结束。第三站离开从旧值 40.1 改为 40.4，因为原始排队 4.3 乘高峰系数后为 4.7。停留 75 分钟时第三站排队跨过第 90 分钟，末段 4.3 分钟。
- Python 和离线 SQLite 对 0、25、75、90、1440 分钟五组固定值断言，覆盖预览、确认、重开、导出读取，另验壁摊预警时间。两条建议已处理：手调拆段解释先移段或删除、保留草稿；跨日时间加日期偏移。
- `python3 scripts/agent_guard.py run-tests` 特性：已记录 ecd0f5fa48 在 with-pymupdf 环境测试通过（45 个测试模块，56s）；已记录 ecd0f5fa48 在 without-pymupdf 环境测试通过（45 个测试模块，34s）。集成 `925ce0c4889f561701c33db2b9d960547ce9afe7`：已记录 925ce0c488 在 with-pymupdf 环境测试通过（46 个测试模块，64s）；已记录 925ce0c488 在 without-pymupdf 环境测试通过（46 个测试模块，38s）。[特性 CI 两项 verify 均成功](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50521592189)。用例见 testing.md；截图沿用首轮操作记录。

## 独立代审 · Round 1 · WorkBuddy（受委托接手）

**请求修改，R1 阻塞。** 基线 `cfe512e128464c997d7050c4c3e7980b08c9a4b4`。[特性 CI](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50519528915) 与 [集成 68525db CI](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50520244469) 两个 verify 均成功。`check-spec` 和 `python3 -m unittest -v tests.test_m29_waypoints`（5 项）通过。另测拆散有途经点的站对会拒绝，重读后原点及备注仍在。用相同 4、12、40 个東1 カ区样例对照 deea372 与特性提交的 shortest，三组完整路线对象一致，原 500 ms 断言保留。与后合入 M28 的 main 2d23baa 试合并无文本冲突。未独立复跑真机或全量。

### R1（高）途经点停留跨入新步速时段后，后续普通路段仍按旧出发时间计时

`backend/route_plan.py:249–299` 和 `static/core/route_plan.js:253–302` 只有当前段带手动路径时才重算步行时间。其余段沿用原 `leg_mins` 再平移 ETA；前一段的停留会改变下一段出发时刻，可能跨过 `backend/router.py:1048–1053` 的步速分界。两端一致但都算早了，影响后续到达时间和结束时间。

复现：复用 `tests.test_m29_waypoints.Waypoints`，按顺序 `load(['東1 カ-18a','東1 カ-13a','東1 カ-48a','東3 ヒ-02a'])`，`p = self.path(1)`，`p['visits'][0].update(x=85.15, y=53.6, stay_mins=25)`，只在第 2→3 站添加该点，第 3→4 站不手调。用 `m20.payload(self.route, manual_paths=[p])` 预览、确认、重开。对照不停车时末段 181 米需 3.3 分钟；停车后第 3 站 `leave_min=40.1`（11:10），此时步速 28 米/分，`router.travel_cost` 按新时刻返回 **6.5 分钟**，但第 4 站仍为 **3.3 分钟**、ETA 11:14。Python 预览、确认、重开、`read_route(export=True)` 和 JS 离线 SQLite 确认重开一致复现，单段低估 3.2 分钟。

请在固定站序和既定途经约束下，从首个时间变动的路段起，按更新后的时间逐段重算普通段和手动段的步行、排队、ETA、离开及结束时间，同步校验迟到标记和提醒；不要只平移旧时间。给 Python 和离线 JS 补上述 0/25 分钟对照以及跨 90 分钟边界的回归，断言末段实际耗时、后续 ETA、总时长及保存重开一致，不能只比较两端相等。

### 其他观察（非阻塞）

- 手动交换第 2、3 站命中的是“手动路径必须对应当前顺序中的有向相邻站点”，建议和策略重排统一提示先移段或删除，并明确草稿已保留。
- 允许停留 1440 分钟时，四站原样例实测总长 1460 分钟，结束仅显示 10:50（零停留为 10:51），建议跨日时显示日期偏移，避免误解为当天。

请在原单回复 R1，更新 testing.md 和特性提交，双环境 CI 通过后置 `FIXED_READY_FOR_REVERIFY`。

## 开发方提审记录

特性分支 `feat/m29-path-edit-waypoints`，基于 deea372（含正式合入的 M26）。整单，独立于 M30。需求、设计、执行记录及用例见 [Spec](../../specs/m29-path-edit-waypoints/requirements.md) 和 [测试记录](../../specs/m29-path-edit-waypoints/testing.md)。

从第 2 站東1 カ-13a 到第 3 站カ-48a，拖动橙线从岛上方改走下方，只改变走法。旧 M20 的 waypoints 读作隐藏 controls；主动添加才产生 visits。恢复本段最短保留途经点；重排拆散有途经点的路段时拒绝并说明先移段或删除。新旧字段不混用。地图和清单以菱形区分，停留推移后续到达和结束时间。选点期间保持动线编辑状态，沿用 M30 双向入口保护，未改区域框选或染色。

越界说明：venue 的 backend/router.py 仅在最短规划候选累计距离已不可能改善时停止累加，非负距离与原 1 米改进判断不变，不改规则、路网及阈值；backend/exporter.py、backend/pdf_exporter.py 输出途经点文本和地图标注；offline 的 static/core/data_provider.js 仅同步离线 Markdown 导出。未新增依赖或接口。

## 验证记录

- `python3 scripts/agent_guard.py run-tests`：最终特性 cfe512e，安装/不安装 PyMuPDF 分别通过 45/45 个测试模块（23/22 秒）。本地含 M30 的集成 d32b7e4 分别通过 46/46 个模块（25/23 秒）。仅手工合并索引冲突，保留已有条目。
- [最终特性远端 CI](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50519528915)：verify (with-pymupdf) 和 verify (without-pymupdf) 均 success。前版 M13 40 摊最短规划超时，保留 500 ms 断言，优化后本地 `COMIKET_PERF_STRICT=1 python3 -m unittest tests.test_nav_mesh_routing.TestM13NavMeshRouting.test_tc_m13_08_performance_benchmark` 通过。
- `python3 -m unittest tests.test_m29_waypoints`：5 项通过；覆盖三图、同图跨厅、跨图跨日拒绝、锁定、冲突、旧版兼容配合 M20、停留与 Python/离线 SQLite 一致性。
- `NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m29_browser.js`：本地真实应用临时账号，两个视口各连续拖动 10 次；无新增标记或站点，撤销重做、选点、排序、恢复最短、保存重开、点按及拖动标记、编辑备注与停留、移段、删除后取消通过。手机为 Chrome 视口模拟，不代表真机测试。

#### 功能截图

| 操作 | 手机 375px | 桌面 1440px |
| --- | --- | --- |
| 调整走法：橙线改走カ区下方，不新增标记 | ![手机调整走法](screenshots/phase-m29/mobile-375-drag.png) | ![桌面调整走法](screenshots/phase-m29/desktop-1440-drag.png) |
| 添加途经点：选择插入站对并填写备注 | ![手机添加](screenshots/phase-m29/mobile-375-form.png) | ![桌面添加](screenshots/phase-m29/desktop-1440-form.png) |
| 两个途经点的备注、停留与顺序 | ![手机清单](screenshots/phase-m29/mobile-375-list.png) | ![桌面清单](screenshots/phase-m29/desktop-1440-list.png) |
| 确认生效后重新加载、打开编辑器 | ![手机重开](screenshots/phase-m29/mobile-375-reopen.png) | ![桌面重开](screenshots/phase-m29/desktop-1440-reopen.png) |

### 主管 override 合入 · 2026-12-20 02:16（看板按钮）
jing 于 2026-12-20 02:16 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `FIXED_READY_FOR_REVERIFY`（第 2 轮），由 jing 本人审核后合入 `reviewed_commit` ecd0f5f。上面的状态与终止标记由合并脚本按 jing 的 override 写入，隐私检查照常执行；其他检查的结果只作提醒，见合入输出。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
