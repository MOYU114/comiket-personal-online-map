# M35 测试

2ae25f4：python3 -m unittest discover -s tests -p 'test_m35*.py' 通过 1 项含 Node 对照；COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境通过（47 模块）。M34 只读加载两端 plan_day/planDay，e7→w12 纯端点配置 2 分钟，均 10:30→10:32。未实机核验展示。

计划：Python 与 Node 同例覆盖回馆、同图、未知耗时、端点、跨天拒绝和空行程。执行 python3 scripts/agent_guard.py run-tests，保留 M29 和 40 摊 500ms 回归。
