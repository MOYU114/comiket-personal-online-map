# 验证计划
临时 SQLite 与 Node：默认优化计数零，幂等、跨连接与换号，增删已买、票种权重、端点、手绘和插入顺序。
真实 42 摊读和新增各 ≤300ms，插入 ≤200ms；COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境，40 摊 shortest <500ms。
