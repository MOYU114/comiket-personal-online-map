---
phase: phase-m31
specs:
  - specs/m31-field-startup
branch: test/integration
reviewed_commit: 8f508b611aef6241798af3036aa2d09c20f2aa85
round: 2
scope: offline
scope_exempt: "static/core/pwa_startup.js 隔离启动读取与动线恢复；static/app.js (+21/-17) 接入请求合并与等待提示，不改路由算法。"
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T11:12:52+08:00
---

## 第二轮返修回复（原始记录见下）

- R1：慢 GET 被 8+7 秒读预算中止、重发并误入本地计算。将 route 从关键项预算及校验移除，仅配置、身份和清单沿用预算。M28/M31 浏览器整组通过，11 秒及 20 秒均只请求一次，显示服务端标记，零本地重算。
- R2：10 秒作废刷新序号会吞掉迟到响应且允许叠加。在线等待仅更新提示，合并在途请求，真正失败后才允许重试。20 秒 503 后手动恢复、POST 合并、换号和切日隔离通过。缺图保护保留；南馆混排另由 M32 接线。
- 基于 main 9a0ff81。8a1103f3b0ce1a9bdcffe9133b0460bd3a421f6c 严格隔离各 47 模块通过，CI 50572405834 双绿。历史 1288.60、863.69 ms 失败均保留，见 testing.md。

# M31 现场启动

清单首绘不再等待后台动线。路网校验与恢复分别设置 5 秒和 10 秒超时，失败允许原页重试。请重点审查切换用户、日期、刷新代次及注销后的旧回调隔离。基于 f7396a5f401b5c77f07073d84353040c95ea21c7，无其他待审功能依赖。

## 实测与限制

详见 specs/m31-field-startup/testing.md。开发者在 8eb0bf53afb2ce934a475b1b7a651eb43a53a6f0 对应版本完成 M28、M31 浏览器整组验证：关键启动项挂起仍阻塞；后台 route 挂起时清单可用，超时局部重试恢复；坏图、缺图不规划，检查跨账号成功与失败回调丢弃。旧 M28 第 145 行等待已清除的启动阶段曾超时，已按关键项与后台项分别验证。未附真机或双尺寸截图。

本地非严格两环境各 46 模块通过。独立严格 40 摊基准曾用时 569.53、668.52 ms，均超过 <500 ms 要求。并发结束后独占窗口串行单次执行 `COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests`，原提交 with/without PyMuPDF 各 46 模块通过（24/21 秒）；无法以 ps 独立核查进程，未取得通过时的单项耗时，不推断超限原因或宣称波动消失。未改阈值。原提交 CI 50534098940 与仅补测试记录后的评审基线 CI 50534506054 均双环境通过。

## Claude 评审 · Round 1（reviewed_commit 895ea7d，对照 main 90181d8 与 docs/constitution.md）

结论：**CHANGES_REQUESTED**。清单首绘与动线解耦的方向正确，切换用户、日期、刷新代次、注销后的旧回调都有丢弃判断，`revoke()` 清空 `graphStates` 和重试按钮也对。但慢动线请求仍会被 M28 的读预算掐断，这正是现场「地图和路线加载慢」的直接原因，必须在本单一起修。

### R1（必须修）：`GET /api/route` 仍在 M28 启动读预算里
- `static/core/pwa_startup.js:4` 的 `paths` 仍含 `'/api/route':'route'`。`app.js api()` 经 `ComiketStartup.request()` 发 GET，启动结束后首次 8 秒、重试 7 秒就 abort。
- 后端 `read_route` 每次现算（40 摊左右实测约 7 秒），接近或超过 8 秒时：第一次被掐断，重试又让服务器再算一遍；两次都超时就抛 `CMK_READ_TIMEOUT`（name 为 `NetworkError`），`data_provider.planRoute` 的 `isNetworkError` 会把它当断网，转去 `offlinePlanRoute` 在手机上本地重算一条路线。也就是联网但服务器慢时，用户看到的是本地算的另一条路线，违背宪章原则 2「默认只显示用户自己排好的路线」与原则 6「两端路线一致」。
- 修法：从 `paths` 删掉 `/api/route`（连同 `stage==='route'` 的 payload 校验），动线请求只受 M31 自己的超时控制；读预算只保留 config、identity、booths 三个关键启动项，与 M31 「只有清单是关键项」的设计一致。同步改 `tests/m28_browser.js` 中依赖 route 预算的断言，并补一条用例：route 响应 9–12 秒到达时，只请求一次、页面显示该响应、不走本地重算。

### R2（必须修）：动线超时后迟到的结果被丢弃，重试会叠加请求
- `startRoute()` 用 `bounded()` 10 秒包住 `refreshRouteAndRender()`；超时进 `catch` 后 `++routeRefresh`，即使服务器第 11 秒返回正确结果也会因 token 不符被丢弃，用户只能点重试再等一轮，服务器又从头算。
- 修法建议：10 秒到时只把提示改成「动线仍在计算，清单可用」，不作废当前 token；真正失败（网络错误、HTTP 错误）才显示「点击重试」。在途请求未结束时按钮不再发第二个请求。超时时长可放宽到 30 秒左右或干脆不设，只要不阻塞清单。

### 备注（不阻断，记给后续路线显示 v3 需求）
- 启动时仍以 `mode=smart` 调 `GET /api/route`，即每次打开都由服务器自动规划一次。宪章 2026-12-20 决策（默认只显示已存路线，只在点「重新规划」时计算）标注「尚未实现」，不属于 M31 范围，但 v3 落地时应把启动读改成「读已存路线」，不再现算。
- `canPlan()` 在客户端路网缺失或损坏时会拦住联网动线显示。联网时动线由服务器算，客户端路网只用于实时改道；v3 改为显示已存路线后，建议坏图时仍显示已存路线，只禁用实时改道。

### 合入顺序
M31 应先于 M32、M35 合入 main；M32、M35 需在 M31 合入后 rebase（`static/app.js`、`static/core/pwa_startup.js` 附近可能冲突，见各自评审单）。

## Claude 复审 · Round 2（reviewed_commit 8f508b6，基于 main 9a0ff81）

结论：**APPROVED_TERMINATE**。

- **R1 已修**：`pwa_startup.js` 的 `paths` 只剩 config、identity、booths，route 的 payload 校验也已移出。`/api/route` 改走 `routeRequest()`，没有 abort 计时、不重试，只有真正的网络错误才会进入 `data_provider` 的离线计算。`tests/m28_browser.js` 改为 route 挂起 20 秒时只请求 1 次、启动不出现 `startupStage`，并且不出现 retry/timeout 事件。
- **R2 已修**：联网时 `startRoute()` 不再用 10 秒 `bounded()` 包住动线刷新，也不再作废序号，所以迟到的结果会正常显示。只有请求真正失败时，`calculating()` 才把提示改成「点击重试」。同参数的在途 GET/POST 由 `flights` 合并，换号时 `revoke()` 会清空。离线本地计算仍保留 10 秒上限，合理。
- **隔离**：`refreshRouteAndRender` 的 `current()` 现在同时核对用户、启动代次、序号、所选日期和是否在编辑草稿。切日时先清空 `ui.route`，避免短暂显示上一天的路线。
- CI 50572405834、50573359313 双环境通过；8f508b6 之后只有评审单提交。

不阻断的遗留项（记给路线显示 v3）：联网动线现在没有任何上限，服务器卡死时提示会一直停在「计算中」。v3 改成读取已存路线后，这个问题自然消失；如果 v3 之前现场反馈卡住，可以加一个只改提示、不作废请求的长计时（例如 60 秒）。

### 主管终审 · 走 GitHub PR（2026-12-20 11:12 开单）
合入脚本把本单做成 PR（分支 `merge/phase-m31`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
