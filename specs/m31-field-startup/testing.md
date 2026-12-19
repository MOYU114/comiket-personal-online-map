# M31 现场启动 · testing

## 76c8190 后的浏览器回归

M28、M31 两个脚本完整通过。旧 M28:145 把后台 route 当成启动前置条件，等待已被 interactive 清除的 #startupStage。config、auth/me、booths 仍检查该阶段；route 首次挂起时须已可交互、有清单、无全屏恢复；两次读取、retry、timeout 后须显示局部失败，点击重试在原页恢复两步动线。继续覆盖 401、离线及升级。

M31 对悬挂、损坏及缺图验证清单保留、canPlan 为假且零规划请求。修复重试和无关地图异常各触发一次规划；模拟账号切换后旧成功和失败都不能覆盖新账号，另保留注销验证。严格 40 摊独立首测 569.53 ms 超限，保持 <500 ms，最终以提交上的严格门禁及复测为准。

实现 1d55a9c。python3 scripts/agent_guard.py run-tests 两环境通过（46 模块/环境）。COMIKET_PERF_STRICT=1 python3 -m unittest discover -s tests -p test_nav_mesh_routing.py -k performance_benchmark 通过（40 摊 <500ms）。NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m31_browser.js 登录、悬挂、坏图、局部异常、重试、注销丢弃通过。node tests/m28_browser.js R1/R2/R3 通过，145 行 route 悬挂仍要求 #startupStage，非阻塞首绘下超时，后续未验证。
