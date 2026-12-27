---
phase: phase-m26
scope: editor
scope_exempt:
  - scripts/build_nav_graph.py
  - data/nav_graph_C109.json
  - data/booth_cells_C109.json
  - backend/router.py
  - static/core/router.js
  - scripts/export_golden_vectors.py
  - tests/fixtures/golden_vectors.json
  - tests/test_hall_api.py
  - tests/test_hall_routing.py
specs:
  - specs/m26-lane-snap-fix
branch: test/integration
reviewed_commit: 185198ee1b16e30fbeb7c111a7fc5410b341beba
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: workbuddy-review
implementer: workbuddy
release_revision: ""
release_url: ""
updated_at: 2026-12-20T00:14:39+08:00
review_override: "jing 2026-12-20T00:14:39+08:00 (owner override, no Claude approval; status was FIXED_READY_FOR_REVERIFY)"
---
# M26 岛间泳道和第 14 站吸附

## Claude 合入后代审 · 2026-12-20（仅代码逻辑，不改状态）

jing 已于 00:14 override 合入 185198e（main fb00de6）。本节为事后代码逻辑复核，**结论：未发现阻塞问题，无需回滚或追加修复单**。CI：185198e 两项 verify 均 success（ee4bb8a 首轮失败为 40 摊性能用例，已由 820f4a2 修复）。

- **路网不穿摊位/岛中缝**：用 main 上 `nav_graph_C109.json` 与 `booth_cells_C109.json` 逐边做 Liang–Barsky：e123/e7/w12 共 1282/535/887 条边，与任一摊位格相交 0；“左右两侧格子都背对该纵边”（背靠背岛中缝）的纵边 0。新增候选线只取岛障碍矩形间 0.25–3.0 的纵向间隙，仍经原碰撞校验，未见误开中缝。
- **终点落在朝向过道一侧**：岛摊/角摊 aisle_xy 在朝向侧且不落入任何格内：合入前 1583 格违规（1262 落入格内、321 在背面），合入后 0。剩余 20 个违规全是 wall 档（e7 A-8..13、w12 あ-22..24/31..33/66..73），与合入前完全相同，属既有数据问题，非本单引入。
- **距离基线**：testing.md 给出逐步对照（原始→加泳道→终点对齐），变化均为缩短且可由“去掉向摊面伸出的短线/新增岛间直行”解释；Android golden 六场景总距离不变，只重导折点，属解释性更新而非放宽容差。
- **Python/JS 一致**：`_booth_face_point` / `_boothFacePoint` 对 exact 岛摊/角摊同样返回 (ax, ay, 0, 0)，接入快路径两端同逻辑；golden 用同一 legacy fixture 重导。
- **小建议（非阻塞）**：① `snapPoint` 的 mesh 兜底容差从 max(tol,6) 降为 tol(3.5)，离路网 3.5–6 的拖放点会变成 free 点，建议恢复兜底容差或在 UI 提示；② `lanesFromNavGraph` 改为坐标精确相等聚类，依赖建图输出坐标完全一致，后续若改建图需保留该前提；③ wall 档 20 格 aisle_xy 落在格内（尤其 w12 あ-22..33 的 x=72 离格约 20 单位），建议另开 venue 小单修正。

## 独立代审 · Round 2 · WorkBuddy · 2026-12-20

**R1 已解决，技术复审通过，未发现新的阻塞项。** 仅针对 `185198ee1b16e30fbeb7c111a7fc5410b341beba`；本次为受委托的独立复核，按 AGENTS.md §4.2 保留正式终审和主管签核状态。

- **性能与等价性**：核实 [50508306409](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50508306409) 首次带 PyMuPDF 为 556.79 ms，同一 SHA 第 2 次两项 verify 成功；集成 `e8dddbf` 两项也通过，15/500 ms 断言未变。单组规划内用有向端点索引、精确时钟及 known 区分缓存项；投影快路径按原边序查舍入为零且无遮挡的点，未命中走全量候选。独立取 M13 固定样本，对 `ee4bb8a` 与本提交按同一输入比较完整返回对象，40 摊 shortest、smart 均相等；本机 shortest 326.94 ms → 169.76 ms，另三次 169.82 / 167.59 / 175.33 ms。远端首跑超过阈值，仍需留意波动。
- **吸附与几何**：`test_m26_lane_snap_fix.py` 3/3、`test_m20_phase3.py` 10/10，`check-spec` 通过。独立比对 4701 格键集一致，变化仅为 4287 个 aisle_xy；三馆 1282 / 535 / 887 条边碰撞数均为 0。東2 ハ-08a 直接接入边 452，坐标 (36.95, 53.34)，接入距离 0。前后端对精确岛摊/角摊均使用过道坐标；编辑器已移除灰格，保留真实边吸附及遮挡校验。
- **验证边界**：六张截图尺寸符合 375 / 1440，本轮未重跑浏览器。`tests/m20_browser.js` 的旧门位来自 main，本单仅变更灰格断言，集成版另用 E1b/E1a。`185198e..e8dddbf` 的非评审差异还有 `docs/api.md` 及两个归档 testing.md；直接对集成 HEAD 做严格一致性校验不会通过。合入按特性 SHA 单独校验，不将集成快照当作已审版本。

## 独立代审 · Round 1 · WorkBuddy（按用户委托接手 Claude）

**R1（阻塞）特性提交双环境 CI 均失败。** `ee4bb8a` 的 [Actions 50504612812](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50504612812) 中，[with-pymupdf](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50504612812/job/155835268367) 和 [without-pymupdf](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50504612812/job/155835268609) 都在第 7 步 Full Test Suite 退出 1。公开注解没有失败断言。依据 AGENTS.md §4.6.2，本轮在 CI 门禁退回，未进入实现审查。

- 排查记录：在该 SHA 的独立工作树执行 `COMIKET_PERF_STRICT=1 python3 -m unittest discover -v -s tests -p test_nav_mesh_routing.py -k test_tc_m13_08_performance_benchmark`，3 次均通过。不能据此归因于计时，也不能替代 CI。
- 复审条件：请从上述任务日志提取首个失败用例及断言，修复或给出同一 SHA 重跑通过的证据；在 `specs/m26-lane-snap-fix/testing.md` 记录确切基线、命令和两套结果。同步最新 main 后确认待审 SHA 两项 verify 都成功，按原单回复 R1 并转 `FIXED_READY_FOR_REVERIFY`。

## 原提审说明

ハ/ノ 灰格由编辑器绘制，不是官方摊位或障碍。去掉灰格，补齐局部过道，避免相近泳道合并偏移。保留墙、设施与 Liang–Barsky 校验。

范围说明：venue 的建图脚本、格表、路网及 Python/JS 路由须共同定位接入点；分馆与离线 golden 的生成器、样本和断言同步实测距离，未修改通行规则。特性与集成均通过双环境 run-tests。详见 [距离对比与测试](../../specs/m26-lane-snap-fix/testing.md)。

#### 功能截图

mobile-375：第 13 至 14 站沿ハ与ノ岛间直行。

![mobile-375 第 13 至 14 站沿ハ与ノ岛间直行](screenshots/phase-m26/mobile-375-aisle.png)

mobile-375：拖动途经点至中间泳道 x=36.95。

![mobile-375 拖动途经点至中间泳道 x=36.95](screenshots/phase-m26/mobile-375-drag.png)

mobile-375：第 14 站在ハ-08a 正面过道，半格 y=53.34。

![mobile-375 第 14 站在ハ-08a 正面过道，半格 y=53.34](screenshots/phase-m26/mobile-375-stop14.png)

desktop-1440：第 13 至 14 站沿ハ与ノ岛间直行。

![desktop-1440 第 13 至 14 站沿ハ与ノ岛间直行](screenshots/phase-m26/desktop-1440-aisle.png)

desktop-1440：拖动途经点至中间泳道 x=36.95。

![desktop-1440 拖动途经点至中间泳道 x=36.95](screenshots/phase-m26/desktop-1440-drag.png)

desktop-1440：第 14 站在ハ-08a 正面过道，半格 y=53.34。

![desktop-1440 第 14 站在ハ-08a 正面过道，半格 y=53.34](screenshots/phase-m26/desktop-1440-stop14.png)

## R1 修复回复

原 CI 两项均为 40 摊 shortest 超过 500 ms（1105.95 / 1124.76 ms）。单次规划缓存相同有向端点及精确时钟状态，接入点在真实边上时提前结束投影。新增平局及遮挡测试，未改阈值。特性及集成严格双环境通过，界面未变，沿用六图。新提交首次 with-pymupdf 仍超时： 556.7904339999927 not less than 500.0 : 40-booth shortest plan_route took 556.79ms。同 SHA 失败任务重跑通过，耗时仍有波动。

185198ee1b16e30fbeb7c111a7fc5410b341beba https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50508306409
- verify (with-pymupdf) success https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50508306409/job/155847606341
- verify (without-pymupdf) success https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50508306409/job/155847607294

### 主管 override 合入 · 2026-12-20 00:14（看板按钮）
jing 于 2026-12-20 00:14 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `FIXED_READY_FOR_REVERIFY`（第 2 轮），由 jing 本人审核后合入 `reviewed_commit` 185198e。上面的状态与终止标记由合并脚本按 jing 的 override 写入，隐私检查照常执行；其他检查的结果只作提醒，见合入输出。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
