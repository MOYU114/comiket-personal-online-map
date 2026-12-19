# M35 测试

2026-12-20：基线 f7396a5f401b5c77f07073d84353040c95ea21c7，特性 fb195063f630099e1a8e14ca08fbf05c8e018abc。在其他开发者交还工作树、独占本地全量资源后，单次执行 `COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests`，with-pymupdf 和 without-pymupdf 各 47 个模块全部通过，含 M35 双端对照、M29 途经及 40 摊最短路线 <500ms。未调整阈值或重试。

历史失败保留：此前并发阶段两环境 1110.17 / 788.14ms 超限。相同 Python 和数据的独立归档对照按基线/特性、特性/基线、基线/特性串行执行，基线 3/3、特性 2/3，特性一次 918.70ms 超限。额外分析未观察到调用 plan_day，不计入验收，不据此断定超限原因。

2ae25f4：python3 -m unittest discover -s tests -p 'test_m35*.py' 通过 1 项含 Node 对照；COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境通过（47 模块）。M34 只读加载两端 plan_day/planDay，e7→w12 纯端点配置 2 分钟，均 10:30→10:32。未实机核验展示。

计划：Python 与 Node 同例覆盖回馆、同图、未知耗时、端点、跨天拒绝和空行程。执行 python3 scripts/agent_guard.py run-tests，保留 M29 和 40 摊 500ms 回归。
