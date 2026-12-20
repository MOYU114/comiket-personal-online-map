# M38 测试计划

使用既有 M13 固定随机种子的 40 摊跨馆样本与 M37 同分布的 42 摊真实东馆样本，记录 Python 和 Node 的 shortest、smart 运行耗时并核对两端的站序、总米数和时间。对照完整评分测试早晚时段、候选重排及回馆惩罚。保留原有 CI 计时门槛，执行双环境全量测试与门禁。

## 2026-12-20 联合验证

主线 `64f2e28`，优化前 `ca4d1d0`，实现提交 `62f3a204a26881c0114bc11b15bffcc4abec3b48`。命令为 `python -m unittest tests.test_m38_router_perf tests.test_nav_mesh_routing`，Python 测试以相同 JSON 输入调用 Node 22。40 摊按 M13 的种子 109 抽取东 1–3、东 7 和西 1–2，42 摊按 M37 的东 1–3 取样方式打散。耗时从进入 plan_route / planRoute 开始，包含排序、仿真和折线构建，不含 HTTP、界面或保存。优化前与优化后在相同样本上分别运行一次，保留完整响应做逐字段比较。

| 样本与策略 | Python 3.12 优化前 → 后（ms） | Node 22 优化前 → 后（ms） |
| --- | ---: | ---: |
| 40 摊 shortest | 172.2 → 83.9 | 604.2 → 178.9 |
| 40 摊 smart | 7143.4 → 809.5 | 2140.7 → 335.0 |
| 42 摊 shortest | 143.2 → 146.7 | 462.1 → 64.1 |
| 42 摊 smart | 1886.2 → 435.2 | 838.2 → 141.9 |

四组完整响应在两个运行时与优化前均一致。40 摊 shortest/smart 里程分别为 2811/2872 米，42 摊为 1115/4378 米。额外对照非对称转场、回馆惩罚、时间待定、编辑时钟及 0、24.95、90、105、325 分钟起步，增量评分与全量仿真相等。三起点、搜索轮次和 0.05 / 1 米改进阈值保持一致。

本机负载有波动。另一次 19 项专项联跑的 40 摊 shortest 为 Python 208.0 ms、Node 273.2 ms，smart 为 1539.8/555.3 ms，42 摊 smart 为 662.7/401.0 ms。跨馆 smart 在并发负载下仍可能高于 1 秒目标。40 摊 shortest 的 500 ms 强校验保留在 CI 和显式严格模式。

`uv run --no-project --offline --python 3.12 --with pymupdf python scripts/agent_guard.py run-tests --jobs 2` 首轮 without-pymupdf 49/49 模块通过，with-pymupdf 仅 test_agent_guard.py 创建临时目录时遇到 Errno 28，独立补跑该模块 31/31 通过。两个环境的寻路模块和 Node 检查均通过。联合验收见 M33 testing.md，最终提交和双环境 CI 以联合评审单记录为准。
