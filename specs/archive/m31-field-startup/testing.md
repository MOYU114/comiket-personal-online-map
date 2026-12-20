# M31 现场启动 · testing

第二轮串行验收 `8a1103f3b0ce1a9bdcffe9133b0460bd3a421f6c`：CI 50572405834 两环境通过。前次严格 with-pymupdf 的 40 摊 863.69 ms 超限，without-pymupdf 47 项通过。协调者单独安排的独占窗口仅执行一次 `COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests`，with/without-pymupdf 各 47 模块通过（57/51 s），40 摊仍要求 <500 ms，未输出通过时单项耗时。历史波动未定因。与 f313784 临时组合发现缺图 s12 会拦住混排，交 M32 协同处理，本单保持缺图保护。

第二轮交接（2ef296b，已同步 main 9a0ff81 至 f33c7af）：本地双环境全量第二环境 40 摊实测 **1288.60 ms，失败**（要求 <500 ms），不能以此前独立专项通过代替。对比 main，backend/、data/、tests/test_nav_mesh_routing.py 均无差异；基准直接计时 Python 路由，不执行 M31 浏览器启动或请求合并逻辑，未见直接回归路径。并发负载是可能因素，缺少当时资源采样，无法定因。保留原断言，不重跑刷绿；本机全量由协调者串行安排，双环境 CI 按本次推送 SHA 核验。

实现 83d8162：NODE_PATH=$HOME/.cache/comiket-playwright/node_modules 下 node tests/m31_browser.js、node tests/m28_browser.js 两组通过。11/20 秒服务端标记均回显、各一次、零本地调用；20 秒 503 手动恢复；POST 合并、切日换号和 s12 缺图隔离通过。COMIKET_PERF_STRICT=1 python3 -m unittest discover -s tests -p test_nav_mesh_routing.py -k performance_benchmark 通过 1 项（40 摊 <500ms）。

第二轮计划：M28/M31 全组；11s 成功、20s 失败各一次，无离线重算，手动恢复；切日换号、缺图隔离；严格 40 摊 <500ms、双环境、隐私及提交门禁。

## 原提交 8eb0bf53afb2ce934a475b1b7a651eb43a53a6f0 验收

开发者交接：`NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m28_browser.js` 和同环境 `node tests/m31_browser.js` 两组完整通过，覆盖项见下；本地非严格双环境各 46 模块通过。独立严格 performance_benchmark 的 40 摊用例两次超限（569.53、668.52 ms，均未满足 <500 ms）。此前存在多模块并发，尚不能确定超限原因。原 SHA 的 CI 50534098940 两个 verify 均成功。

多模块并发结束、独占测试窗口交接后，集成执行者未并行调度其他任务（沙箱不允许 ps，未独立核实系统进程）。预先固定在干净原提交串行运行一次 `COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests`，with-pymupdf 46 模块通过（24 s），without-pymupdf 46 模块通过（21 s），退出 0，均已记账。未重试，未调整阈值、路由或覆盖；全量输出未报告该单项具体耗时，不能据此断言性能波动已消失。

## 76c8190 后的浏览器回归

M28、M31 两个脚本完整通过。旧 M28:145 把后台 route 当成启动前置条件，等待已被 interactive 清除的 #startupStage。config、auth/me、booths 仍检查该阶段；route 首次挂起时须已可交互、有清单、无全屏恢复；两次读取、retry、timeout 后须显示局部失败，点击重试在原页恢复两步动线。继续覆盖 401、离线及升级。

M31 对悬挂、损坏及缺图验证清单保留、canPlan 为假且零规划请求。修复重试和无关地图异常各触发一次规划；模拟账号切换后旧成功和失败都不能覆盖新账号，另保留注销验证。严格 40 摊独立首测 569.53 ms 超限，保持 <500 ms，最终以提交上的严格门禁及复测为准。

实现 1d55a9c。python3 scripts/agent_guard.py run-tests 两环境通过（46 模块/环境）。COMIKET_PERF_STRICT=1 python3 -m unittest discover -s tests -p test_nav_mesh_routing.py -k performance_benchmark 通过（40 摊 <500ms）。NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m31_browser.js 登录、悬挂、坏图、局部异常、重试、注销丢弃通过。node tests/m28_browser.js R1/R2/R3 通过，145 行 route 悬挂仍要求 #startupStage，非阻塞首绘下超时，后续未验证。
