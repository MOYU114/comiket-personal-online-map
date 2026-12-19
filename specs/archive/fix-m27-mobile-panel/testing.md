# 修复验证
实现 149d541，截图基线 c2cfa2873c5df0bdec077d78b691a31124ed9f01。`python3 scripts/agent_guard.py run-tests` 双环境均通过，最终复跑基线见评审单 reviewed_commit。
`node tests/m27_mobile_panel_browser.js`（Playwright + Chrome，本地隔离数据）通过：375px 地图页工具栏隐藏但折叠开关可用，触摸换门后确认和取消均启用且中心可命中，馆内点选可取消；768px 节点位置、1440px 面板内重绘和外部点击收起通过。设置 M27_SHOTS 为评审截图目录可复现四图。
