# M36 本机离线草稿 · testing

计划：旧版、同版、未知/错版、未来版，切号重试、分日分活动、区域与停留字段往返。检查四馆缓存和移动资源；python3 scripts/agent_guard.py run-tests，保留 40 摊 500ms。

实现 4ef727f。python3 scripts/agent_guard.py run-tests 双环境通过。COMIKET_PERF_STRICT=1 python3 -m unittest discover -s tests -p test_nav_mesh_routing.py -k performance_benchmark 40 摊 <500ms 通过。NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m36_browser.js 首次登录等待超时，等待 boot 后重跑通过：逆序草稿实际预览、账号活动日期隔离、未来版保护。test_m36_assets.py 验证三馆及合成南馆移动复制；正式南馆 SW 待 B。merge-tree 与 76c8190 无冲突。

## v3 扩展

9f36860 后续：`python3 -m unittest discover -s tests -p test_m36_assets.py` 2 项通过（SQLite ResourceWarning）：资源复制、真实路网手绘控制点与途经点 7 分钟停留、旧几何弃用、新站追加、隔离键与未来版。`node --check` 六个变动 JS 通过。浏览器专项被 Hook 取消，未重试；375/1440、真实 IDB 冷启动、切号迟到、缺图和 M37 联调未验。严格性能及本地全量另行安排。

## M31 + M32 合并验证

c124f31 解四冲突，88e1bba 合 3fe4f59。`python3 -m unittest discover -s tests -p test_m36_assets.py` 2 项通过（SQLite ResourceWarning），含四馆正式资源和手绘途经。`NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m36_merged_browser.js` 首次重复请求未带同一账号头，改经 api 后 375/1440 通过：南馆缺图仍列三摊、东馆两站、本地首画、同参单请求实际延迟 20825/21004ms、模拟切日换号及编辑中迟到、手绘停留 7 分钟、旧版及未来草稿保护。41d5fe7 另加票种及缺图缓存保护；该提交新专项与 `python3 scripts/agent_guard.py run-tests` 串行任务结果待确认，读取任务输出被钩子取消。M37 联调、远端 CI 待验，不提审。

## 基于 64f2e28 的收尾计划

核对 M31 启动及慢请求、M30 双标签区域回放、M32 受控缺图、M29 手绘停留和四馆移动资源。补充同一登录页签断网刷新，无计划时按清单，存在计划时回放，票种变化时重建，编辑中迟到响应无效。运行 375/1440 浏览器、双环境全量、隐私、Spec 与提交门禁。

## 2026-12-20 最终实测

合入 `origin/main@64f2e28` 后，逻辑与回归用例在 `65eabbabc13980def8addc8e5483ffbb991a5fdf`，全屏编辑浮层修复及浏览器断言在 `5985d63d044669e529d158601fd4e483046b533f`。本节取代前面仍待确认的记录。特性分支末次文档提交和对应双环境 CI 由 `phase-m36-review.md` 绑定。

### 自动化测试

- `uv run --no-project --offline --python 3.12 --with pymupdf python scripts/agent_guard.py run-tests --jobs 2` 在 `65eabba` 通过。装有 PyMuPDF 和屏蔽 PyMuPDF 两组各 48/48 个 Python 测试模块，耗时分别为 174 秒、169 秒。37 个静态 JS 文件语法检查、3 个独立 Node 测试通过。
- `uv run --no-project --offline --python 3.12 --with pymupdf python -m unittest tests.test_m36_assets tests.test_m29_waypoints` 通过 9/9。覆盖四馆移动资源复制、旧几何弃用、失效手绘段警告、票种变化和 7 分钟停留。额外使用 Node 22 的内存 SQLite 载入三个未排序摊位，`planRoute({day:1,mode:'custom'})` 的站序与 `listBooths()` 相同，`edit.fixed` 为假。SQLite 驱动报告实验性功能提示。
- `COMIKET_PERF_STRICT=1 uv run --no-project --offline --python 3.12 --with pymupdf python -m unittest -v tests.test_nav_mesh_routing.TestM13NavMeshRouting.test_tc_m13_08_performance_benchmark` 单独执行一次，40 摊 shortest 为 **1134.44 ms，未达 500 ms**。本机同时运行多赛道单测和 Chrome，按约定保留原阈值，以 GitHub CI 双环境严格测试为准。

### Chrome 回归

先设置 `export NODE_PATH="$HOME/.cache/comiket-playwright/node_modules"`。使用本地临时数据库与虚构账号，375px 为 Chrome 触摸模拟，1440px 为桌面点击。未验证实体手机。

| 命令 | 实测结果 |
| --- | --- |
| `node tests/m36_offline_browser.js` | 两屏均通过。打开编辑器后迟到结果不覆盖原稿。经编辑器接口提交一个控制点、一个途经点与 7 分钟停留，点击存到本机和确认，收到 HTTP 200。真实断网刷新恢复已确认计划、备注和停留，变更票种可重建。删除确认计划后逆置清单且清空站序，断网刷新严格沿用清单。恢复草稿进入预览，取消回到清单，切到第二日无草稿，回第一日正确。联网后退出并注册另一账号，旧摊位和草稿均不可见。断网期间动线请求为零。`5985d63` 复测两屏，进入编辑隐藏连接浮层，退出恢复。 |
| 同一断网测试 | `e123/e7/w12/s12` 四张 SVG 的版本头均与当前构建一致，字节数依次为 4983403、3099956、4174561、1979906。Cache Storage 中无 `/api/` 项。 |
| `node tests/m36_browser.js` | 本地首画、旧版迁移、逆序预览、账号/活动/日期隔离、未来版只读及未知字段保留均通过。 |
| `node tests/m36_merged_browser.js` | 在临时服务显式移除南馆路网，两屏均保留三摊清单并只画东馆两站。模拟延迟 20 秒，375/1440 各发一个相同参数请求，分别在 20348/20195 ms 完成。切日、切号、活动、清单变化与编辑中均拒绝迟到结果。 |
| `node tests/m31_browser.js` | 路网失败、损坏、重试、分馆隔离及账号撤销通过。11 秒和 20 秒慢响应各一请求，不自动重算。 |
| `node tests/m32_startup_browser.js` | 明确缺图时纯南馆保留两摊且不画线。混馆保留四摊，东馆两站与纯东馆均为 621 米。东馆图同时损坏时不画线。 |
| `node tests/test_m30_regions.js` 与 `python3 tests/m30_preview.py <临时输出目录>` | 两屏区域选择 12 → 28 → 27 格，路线 5 站，刷新、离线编辑、联网重放及删除通过。双标签共享 IndexedDB、迟到响应和两次关闭网格后冷启动通过。 |
| `node tests/m17_pwa_browser.js` | 58 个公开缓存条目，3 条离线变更重开后保留，重连同步、注销清理及 iOS 提示通过。 |

调试记录：M32 旧用例存在抢在启动完成前登录的时序问题，现等待启动与路网最终状态。M36 断网回归改为显式等待确认响应和本机计划读回。混馆用例在并行负载下一次等待登录后路线超时，带事件记录复验及原脚本复验均通过。刷新时临时服务记录过浏览器中止静态文件传输的断管或连接重置，相关脚本最终均退出 0。M36 独立分支沿用主线现有场馆显示，去门与起终点由 M39/M37/M34 联合分支负责。

## 2026-12-20 离线到在线动线基线回归

实现提交 fb1fb2f7297bcdd789e937f2f7d226d26a94d570。本地首画和离线 route 保留 offline 标记与本地版本，在线恢复时不再先覆盖服务端基线，编辑器遇到本地版本会先触发服务端刷新，在线预览也拒绝把本地哈希发送到 /api/route/preview。python3 -m unittest tests.test_m36_assets tests.test_m20_editor_state tests.test_m21_offline tests.test_pwa_offline 通过 37 项，新增回归确认联网时本地版本返回 ROUTE_BASELINE_REQUIRED 且不发请求。

浏览器补测：NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m36_offline_browser.js 在 375px 与 1440px 均通过，覆盖断网恢复、编辑中迟到响应、离线草稿和联网基线刷新。
