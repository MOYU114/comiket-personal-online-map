# 验证记录

同步主线 90181d8 后 dad452d：COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 两环境均通过端点专项，唯一失败为 tests/test_nav_mesh_routing.py:325，40 摊最短 851.72 / 2321.30 ms，独立复测 1310.30 ms；500 ms 门槛未通过，禁止提审。

50d5579：COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境通过（47 模块），专项 test_m34_endpoints.py 2 项通过。曾将旧请求一并改用首站，M29 时间窗失败，已改为新界面显式请求 __route__，旧接口保留。Python/Node 只读加载 M35 2ae25f4 的分段实现，e7→w12 两端纯通道配置 120 秒，均 10:30→10:32。未验证 M33 正式路网、实机和空站 UI 保存。
Python + Node 检查缺省、固定首尾、非法点、单点、无入口、转场契约与手绘保留。运行 python3 scripts/agent_guard.py run-tests，保留 40 摊 500ms。C/E 真数据待集成。

## 1f1a7c3e19 · 分支回归

- `COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests` 通过，with/without PyMuPDF 各 47 模块，含 JS、M26、M29、M30、40 摊 500ms 原断言。
- `python3 -m unittest discover -s tests -p test_m34_endpoints.py` 5 项通过。真实临时库与 Node SQLite provider 验证无站双泳道预览不写、确认重读、几何一致，Python 另验已购端点读时恢复自动、新请求拒绝。
- `NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m34_browser.js` Chrome 375/1440 均通过，真实页面点击两点、路径层、确认、重载再开。修复 dayOrigin 子元素缺失启动异常及无站本地图未就绪导致不能选点。M29 浏览器原断言（截图仅存内存）双尺寸各十次拖拽及途经点重开通过，修复预载失效后编辑器路网重试。
- 临时进程只读 git show fb19506:backend/route_groups.py 注入 plan_day，SQLite 三站 e123→e7→e123 确认与重读分段相同，两次各 420 秒。未合入其他分支；无 E 跨图明确报错。M33 正式图、F 的 Web 离线快照与真机待联合验证，未单独执行 M28 现场脚本。
