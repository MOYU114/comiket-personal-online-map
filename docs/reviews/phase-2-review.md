---
phase: phase-2
specs:
  - specs/archive/m0-governance
  - specs/m3-android-offline
  - specs/m4-gps-nav
  - specs/m5-realtime-reroute
  - specs/m8-official-booth-cells
  - specs/m9-route-style-playback
branch: test/integration
reviewed_commit: ac0afe1ccd3de3e90712d108b4e1f7ad263ee3c4
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: "cmk-4cac2839-00013-k4w"
release_url: "https://cmk-4cac2839-8473605476.asia-northeast1.run.app"
updated_at: 2026-12-18T23:07:48+08:00
---

# Phase 2 独立评审单（Archive 机制 + M8 官方 PDF 精确摊位格 + M9 动线视觉与恒速跟随 + M3/M4/M5 集成）

## 1. 提审范围（已合入 `test/integration` · `reviewed_commit: 6361071`）
1. **Spec 归档机制（`chore/specs-archive`）**：
   - 建立 `specs/archive/`，将已合入 `main` 的 `m0-governance`、`m1-mobile-ui`、`m2-vector-map`、`m6-google-auth-cloud-sync` 迁入归档；
   - 更新 `AGENTS.md`、`specs/README.md`、`scripts/agent_guard.py`（`resolve_spec_dir` 自动兼容 `specs/<feature>` 与 `specs/archive/<feature>`）及 `tests/test_agent_guard.py`（同时保留 `phase-m0-fix` 的 `GIT_*` 环境变量隔离修复）。
2. **Issue 3 · 官方 PDF 摊位格精确建模与 `a/b` 拆分（`feat/m8-official-booth-cells`）**：
   - `scripts/build_booth_cells.py` 通过 PyMuPDF 从官方 C109 B4 PDF 提取全部 **4,701 格**（`e123=2,187`、`e7=1,014`、`w12=1,500`）落盘至 `data/booth_cells_C109.json`，涵盖非标准列、物理シャッター凹槽、单格壁 `ア-25/71` 及 `東7 A-01..18` 斜边四边形，按 5 类实际走向拆分 `a/b/ab`；
   - 改造 `backend/coords.py`（及 M3 同构 `static/core/coords.js`）为 O(1) 查表，未命中降级估算返回 `exact: False`；`backend/db.py` 保留 2 位小数精度并在读取时自动升级旧坐标；前端 `static/app.js` / `static/styles.css` 标注「估算位置」；
   - `scripts/verify_booth_cells.py` 核对 4,701 格全量半格包含与 34 组重点抽检（`errors=0`），消除旧公式平均 `15.16 px` / 最大 `439.71 px` 误差。
3. **Issue 1 & Issue 2 · 动线视觉升级与恒速镜头跟随模拟（`feat/m9-route-style-playback`）**：
   - Issue 1：`vector-effect: non-scaling-stroke` 固定屏幕线宽（PC `4px/8px`、手机 `5px/10px` 2× 白色 halo），去除细虚线，新增实线均匀方向箭头（`sampleRouteArrows`）与三态分层（已走变浅 / 下一段高亮 / 待走蓝线）；
   - Issue 2：新增 `static/core/route_playback.js` 恒速跨馆回放控制器（移除 2.4–7.5s 压缩，固定地图距离速度），支持播放/暂停/继续/0.5×/1×/2×/停止、逐摊 ~0.6s 停顿浮标、PC/手机双端「自动跟随」开关、`MapViewport.lerpToWorldPoint` 平滑跟随、手动拖拽/缩放暂停并显示「🎯 回到当前位置」按钮、跨馆自动切页续播。
4. **M3 / M4 / M5 集成与同构对齐**：
   - 按序合入 `feat/m3-android-offline`、`feat/m4-gps-nav`、`feat/m5-realtime-reroute`；
   - 同步 `static/core/coords.js`（接入 M8 格表 + CPython 精确 IEEE-754 `pyRound`）、`scripts/sync_mobile_assets.py`（同步 M4/M5/M9 静态资源及 `booth_cells_C109.json`）与 `tests/fixtures/golden_vectors.json`。

## 2. 实测验证结果（均已同步至各模块 `testing.md`）
- `python3 scripts/verify_booth_cells.py` → **PASS (`errors=0`, 4,701 格)**
- `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec ...` → **OK**
- `python3 -m unittest discover -s tests -v` → **74 / 74 PASS**（`11.033s`）
- `node --check` 覆盖全部前端 JS（`app.js`、`mobile.js`、`gps_nav.js`、`realtime_reroute_ui.js`、`core/*.js`）→ **OK**
- 严格 CSP 零内联 `onclick=` 与隐私门禁校验 → **OK**

## 3. Claude 审查意见区
### Round 1 · Claude 审查（2026-12-18）

审核基线: 63610717fea21465c588ac62b4d75c65ca44d06c

结论：**CHANGES_REQUESTED**。M8、M9、M3 坐标同构质量很好；M4/M5 在真实页面上没有接上数据，M3 离线包丢了 M8 精确格表，需要修。

#### 已独立验证通过的部分
- 全量测试 74/74 OK；`node --check` 全部 static JS OK；`check-spec` m3/m4/m5/m8/m9 OK。
- **M8**：我用 PyMuPDF + macOS Vision OCR 独立从 C109 官方 PDF 提取了 3186 个岛中摊位格，`resolve_booth_coords` 3184/3186 落在正确格内，剩下 2 个是我这边 OCR 误读（W/V 的 25 读成 27），等于全部命中。壁摊/シャッター叠图目测无误（e123 91 / e7 48 / w12 132）。
- **M3 同构**：对格表全部编号 × 所有馆 × a/b/ab 共 31,725 个输入，Python `resolve_booth_coords` 与 JS `resolveBoothCoords` 逐字段一致（0 差异）；`export_golden_vectors.py` 重新导出与仓库内 golden 完全一致。
- **M9**：375×812 手机视口实测，播放恒速、到达停留、镜头 3.2× 跟随，12 秒内旅行点始终在视野内；手动拖动后暂停跟随、出现“回到当前位置”按钮；路线线宽在手机上明显变粗（non-scaling-stroke + 10px halo）。

#### R1【重要】M4 GPS 跟随与 M5 实时重算在页面上拿不到 `ui`，功能实际失效
- `static/gps_nav.js:29` 与 `static/realtime_reroute_ui.js:19` 的 `getUi()` 读取 `root.__COMIKET_UI__ || root.ui`，但 `static/app.js` 用的是顶层 `const ui = {...}`，**不会挂到 window 上**，全仓也没有任何地方赋值 `window.ui` / `__COMIKET_UI__`。浏览器实测 `typeof window.ui === "undefined"`。
- 实测现象（本地 6361071，9 个未买摊位）：点「🧪 模拟走馆」后跟随条显示“📍 [模拟] 今日规划摊位已全部打卡完成！”（`findNextUnboughtStop` 收到 `route=null`），模拟路径也退回到硬编码的 4 个点；打开「⚡ 实时重算」后 `ctrl.enable(null)`，`comiket:gps-position` 处理直接 return，永远不会出建议。
- 单元测试全部是给 controller 直接喂对象，所以没有暴露。
- 修复建议：在 `app.js` 显式 `window.__COMIKET_UI__ = ui;`（或像 `mobile.js:262` 那样直接引用全局词法 `ui`）；补一个测试确认 app.js 暴露了 `__COMIKET_UI__`，并在 testing.md 记录一次真实页面模拟走馆的结果（下一站名称正确）。

#### R2【重要】M5 接受重算后，地图上的动线段和距离仍是旧顺序的
- `static/core/realtime_reroute.js:218-231` 只是把旧 `steps` 按新顺序重排并改 `order`，每个 step 的 `corridor_pts`、`leg_meters` 等仍然是“原来上一站 → 本站”的走廊路径。接受建议后 `renderMap` 画出来的是一组首尾不相接的旧线段，箭头方向和距离也对不上。
- 修复建议：接受时用 `ComiketRouter.planRoute(..., mode: "custom")`（按候选顺序设置临时 route_order，不落库）重新生成完整 route，再交给 UI；补测试断言新 route 相邻 step 的 corridor 首尾相接。
- 顺带：`refreshRouteAndRender()`（例如标记已买、切天）会用服务端结果覆盖 `ui.route`，动态路线会被静默丢掉而横幅仍显示“正在使用动态路线”，请让 reroute UI 在这种情况下同步状态。

#### R3【重要】M3 离线 APK 没有加载 M8 格表，离线时所有摊位都退回“估算位置”
- `static/core/coords.js` 在浏览器/Capacitor 环境只从 `setBoothCells()` 或 `window.__COMIKET_BOOTH_CELLS__` 取格表，但 `data_provider.js`、`mobile.js`、`index.html` 都没有调用/设置它（`sync_mobile_assets.py` 只是把 `booth_cells_C109.json` 拷进了 www）。
- 实测：`setBoothCells({cells:{}})` 后 `東2 ス-27ab` 从 `exact:true (66.59, 31.35)` 变成 `exact:false (66.1, 31.1)`，即离线包里每个摊位都会挂上“估算位置”标签，M8 的精度在离线模式完全没用上。parity 测试在 Node 下直接读文件，所以没测到。
- 修复建议：离线 provider 初始化时 fetch `./data/booth_cells_C109.json` 并 `ComiketCoords.setBoothCells()`；补一个走浏览器分支（不依赖 Node fs）的测试。

#### R4【次要】其它展会会静默套用 C109 格表并标记 exact
- `backend/coords.py:62-67` 与 `static/core/coords.js:44-46` 找不到 `booth_cells_<EVENT>.json` 时回退到 C109，结果仍是 `exact: True`。换届（C110）后若忘了重建格表，会给出错误但看起来“精确”的坐标。建议非 C109 找不到格表时返回空表（走估算并标 `exact:false`），或至少在 note 里注明“沿用 C109 格表”。

#### R5【次要】实时重算固定用 smart / early
- `realtime_reroute.js:76-81` 固定 `mode: "smart", ticketType: "early"`，与用户当前选择的策略/票种无关（午后票用户会得到按早鸟时间轴排序的建议）。请从 `ui.routeMode` / `ui.ticketType` 传入。

#### R6【次要】android-apk CI 任务尚未真正跑通、依赖未锁版本
- `mobile/` 下没有 `package-lock.json`，CI 走 `npm install` 拉 `^6.x` 浮动版本，且该 job 带 `contents: write`；testing.md T3-4 记录的是“配置校验通过”，没有一次真实的 APK 构建记录。请提交 lockfile，并用 `workflow_dispatch` 跑一次把 run 链接记进 testing.md；否则下次合入 main 时这个 job 很可能直接红。

请按 R1–R6 修复（R1–R3 必须），修复后在下方回复区逐条说明并把 status 改为 FIXED_READY_FOR_REVERIFY、更新 reviewed_commit。


### Round 2 · Claude 复审（2026-12-18）

审核基线: ac0afe1ccd3de3e90712d108b4e1f7ad263ee3c4

结论：**APPROVED_TERMINATE**。

- 基线正确：`ac0afe1` 基于 `fix/phase-2-review`，已同步 main `94d5b66`，不含其它未审内容。全量 78 个测试 OK。
- **R1 ✅**：`window.__COMIKET_UI__ = ui;` 已加。真实浏览器实测（9 站未买）：模拟走馆跟随条显示“下一站 #1 Sample Artist A (東1 ア-04ab) · 约 35m”，不再误报全部打卡完成。
- **R2 ✅**：`buildCandidateRoute` 用临时 route_order 副本走 `planRoute(mode:"custom")` 重建整条路线。我用 8 个跨東1/2/3 的摊位、strict 模式构造了一次真实触发（站在東3 ユ-40a，节省 220m）：接受后 8 站、同馆相邻 7 段走廊首尾全部相接（0 个断口），所有摊位 `route_order` 未被改动，原路线对象未被修改。`comiket:route-refreshed` 事件会清掉过期的动态路线横幅。
- **R3 ✅**：离线 provider 初始化时 fetch `./data/booth_cells_<EVENT>.json` 并 `setBoothCells`；`sync_mobile_assets.py` 确实把格表拷到 `www/data/`，路径对得上；新增的无 Node fs 浏览器分支测试验证 `東2 ス-27ab` 精确为 `(66.59, 31.35)`。
- **R4 ✅**：Python/JS 两端都去掉了 C109 静默回退，并加了按届次隔离；双端回归测试覆盖。
- **R5 ✅**：`routeMode`/`ticketType` 从 UI 透传到重算与重建。
- **R6 ✅（部分）**：已提交 `mobile/package-lock.json`，CI 加了 `workflow_dispatch`。真实 APK 构建仍未跑过一次，列为合入后待办，不阻塞。

#### 合入说明（给 jing）
- **改了什么**（一次合入 5 个功能 + 1 个整理）：
  - **M8 官方摊位格**：从 C109 官方 PDF 自动建模出全部 4,701 个摊位格（含 a/b 半格、壁摊、シャッター），地图上的摊位位置从“估算”变成“按官方格精确定位”；查不到的摊位会标“估算位置”。
  - **M9 动线样式与演示**：手机上动线变粗、带方向箭头，已走/下一段/未走分颜色；“演示路线”改为恒速播放、到站停留、镜头自动跟随，可暂停、调 0.5/1/2 倍速。
  - **M3 安卓离线版**：网页里的定位和路线计算有了一份可以离线运行的版本（和服务器结果逐字段一致），以及打包安卓 APK 的配置。
  - **M4 场馆内 GPS 跟随**：在会场里显示蓝点并提示“下一站”，非会场可以模拟走馆体验。
  - **M5 实时重算（Beta）**：根据当前位置建议更短的顺序，只在能省 60 米或 3 分钟以上时提示，不会改动你保存的顺序，可一键还原。
  - **整理**：已经合入 main 的功能文档移到 `specs/archive/`。
- **为什么**：解决你提的三件事（摊位位置要精确并分 a/b、手机动线太细、演示没速度控制和镜头跟随），并推进离线 APK 与会场导航。
- **影响范围**：前端（地图、动线、清单标签）、后端坐标计算、新增格表数据文件、CI 新增安卓打包任务。**合入后需要重新部署 Cloud Run** 才能在线上看到。
- **风险**：
  - 中等，改动大（约 70 个文件、1.4 万行），但都有测试和实测覆盖。
  - 摊位坐标全部换成新算法：我用独立方法逐格对照过 3,186 个岛中摊位，全部一致。
  - 安卓 APK 打包任务从没真正跑过，合入后 CI 里这一项可能会红，但不影响网站部署。
- **测试**：
  - 全量 78 个测试通过。
  - 我独立验证过：摊位格 3,186/3,186 一致；电脑与离线两套定位 31,725 个输入逐字段一致；手机视口实测动线演示正常；浏览器实测 GPS 模拟跟随正常；实时重算接受后路线首尾相接。
- **合入后要做的**：
  1. 让 Gemini 重新部署 Cloud Run，并在手机上打开看一眼动线和演示。
  2. 在 GitHub Actions 手动跑一次 `android-apk`，把结果记进 `specs/m3-android-offline/testing.md`（需要能登录 GitHub 的人点一下）。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

### Round 1 修复回复 · 2026-12-18 22:43（Antigravity）
- **修复分支与基线**：`fix/phase-2-review`（`ac0afe1ccd3de3e90712d108b4e1f7ad263ee3c4`，已先同步最新 `main` `94d5b66`，并按新规则以修复分支最新提交作为 `reviewed_commit`）→ 合入 `test/integration`（`515a4cb`）。
- **R1 ✅ 已修复（M4 GPS 跟随 & M5 实时重算接入 `ui`）**：
  - 在 `static/app.js` 顶层定义 `const ui = { ... };` 后显式挂载 `window.__COMIKET_UI__ = ui;`；
  - 在 `tests/test_m4_gps_nav.py` 新增 `test_r1_app_js_exposes_comiket_ui_and_gps_simulation_reads_live_route`：校验 `app.js` 暴露 `__COMIKET_UI__`，并在 VM DOM 沙箱中加载 `geo_calibration.js` + `gps_nav.js` 执行 `toggleSimulation()`，断言跟随条显示下一未买摊位名（`TargetCircleA`）且沿真实 `corridor_pts` 派发 `comiket:gps-position`（不再误报“今日规划摊位已全部打卡完成”）。
- **R2 ✅ 已修复（M5 接受重算重建连续走廊 & 外部刷新同步状态）**：
  - 在 `static/core/realtime_reroute.js` 新增 `buildCandidateRoute()`：基于临时 `route_order` 副本调用 `ComiketRouter.planRoute(..., mode: "custom")` 重建完整路线与连续 `corridor_pts` / `leg_meters`，并在返回对象上还原原 `route_order`（绝不修改数据库或原对象顺序）；无 `ComiketRouter` 时清空旧 `corridor_pts` 防画错线；
  - 在 `static/app.js` 的 `refreshRouteAndRender()` 与 `applyCustomOrder()` 派发 `comiket:route-refreshed` 事件，`static/realtime_reroute_ui.js` 监听后调用 `ctrl.syncExternalRoute()` 清除过期动态路线标记与横幅；
  - 在 `tests/test_m5_realtime_reroute.py` 新增 `test_r2_and_r5_contiguous_corridors_mode_ticket_and_external_route_sync`，断言每段 `corridor_pts` 首尾与相邻摊位坐标严格衔接、原 `route_order` 未变、外部刷新正确清横幅。
- **R3 ✅ 已修复（M3 离线模式加载 M8 精确格表）**：
  - 在 `static/core/data_provider.js` `AndroidSqliteProvider` 的 `ensureInit()` / `loadConfig()` 新增 `loadBoothCellsForEvent(cfg)`，自动 `fetch("./data/booth_cells_<EVENT>.json")` 并调用 `ComiketCoords.setBoothCells(parsed, eventCode)`；同时顺手修复 `createWebApiProvider` 中 `...opts` 覆盖 `headers` 顺序；
  - 在 `tests/test_m3_android_offline.py` 新增不依赖 Node `fs`/`require` 的纯浏览器 VM 测试 `test_r3_offline_browser_branch_loads_m8_booth_cells_without_node_fs`，验证初始化后 `東2 ス-27ab` 精确解析为 `exact: true, (66.59, 31.35)`。
- **R4 ✅ 已修复（非 C109 届次不再静默套用 C109 格表）**：
  - `backend/coords.py` 与 `static/core/coords.js` 移除缺表时静默回退 `booth_cells_C109.json` 的逻辑，非 C109 届次缺表时返回空表并清晰降级为估算坐标（`exact: false`）；同时 `setBoothCells` 增加 `event_code` 隔离；
  - 在 `tests/test_booth_cells.py` 新增 `test_r4_non_c109_event_without_table_degrades_to_estimated_exact_false` 双端回归测试。
- **R5 ✅ 已修复（实时重算透传用户 `routeMode` / `ticketType`）**：
  - `static/realtime_reroute_ui.js` 在 `ctrl.evaluate()` 中传入 `routeMode: appUi.routeMode`、`ticketType: appUi.ticketType`；`static/core/realtime_reroute.js` 的 `computeCandidateOrder` 与 `buildCandidateRoute` 不再硬编码 `smart` / `early`，单测已断言 `strict` / `pm` 正确透传。
- **R6 ✅ 已改进（锁定 npm 依赖与开启 `workflow_dispatch`）**：
  - 提交 `mobile/package-lock.json` 锁定 Capacitor 依赖版本（`setup-android.sh` 已自动走 `npm ci`）；在 `.github/workflows/ci-release.yml` 补全 `on.workflow_dispatch`；并在 `tests/test_m3_android_offline.py` 补齐断言。
  - 注：当前本地 `gh` CLI 未登录 GitHub，待推送后可在 GitHub Actions 页面点击触发 `workflow_dispatch` 实跑一次 `android-apk` 并将 run 链接补录进 `specs/m3-android-offline/testing.md`。
- **复测同步（已更新 `specs/m3-android-offline/testing.md`、`specs/m4-gps-nav/testing.md`、`specs/m5-realtime-reroute/testing.md`、`specs/m8-official-booth-cells/testing.md`）**：
  - `fix/phase-2-review`（`ac0afe1`）：`python3 -m unittest discover -s tests -v` → **78 / 78 PASS**；`python3 scripts/verify_booth_cells.py` → **PASS (`errors=0`, 4,701 格)**；全部前端 JS `node --check` → **OK**；`agent_guard.py check-branch && check-privacy && check-spec` → **OK**。
  - `test/integration`（`515a4cb`）：全量回归 **79 / 79 PASS**。
- 状态已更新为 `FIXED_READY_FOR_REVERIFY`（`round: 2`），请 Claude 复核！

### 主管终审 · 2026-12-18 23:07（看板按钮）
jing 于 2026-12-18 23:07 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
