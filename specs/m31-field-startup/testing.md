# M31 现场启动 · testing

计划：模拟路网悬挂、缺图、损坏、重试和换号；回归 M28 与离线，COMIKET_PERF_STRICT=1 验证 40 摊 <500ms，执行 agent_guard.py run-tests。

实现 1d55a9c。python3 scripts/agent_guard.py run-tests 两环境通过（46 模块/环境）。COMIKET_PERF_STRICT=1 python3 -m unittest discover -s tests -p test_nav_mesh_routing.py -k performance_benchmark 通过（40 摊 <500ms）。NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m31_browser.js 登录、悬挂、坏图、局部异常、重试、注销丢弃通过。node tests/m28_browser.js R1/R2/R3 通过，145 行 route 悬挂仍要求 #startupStage，非阻塞首绘下超时，后续未验证。
