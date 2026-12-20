# M33 测试记录

2a8e0e1bc1：COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境通过（各47模块）。a4aa326 首次严格运行 583.77ms，改用距离下界剪枝与投影筛选后 40 摊 <500ms 原断言通过。python3 scripts/build_nav_graph.py --cells <(git show bb1d267:data/booth_cells_C109.json) --verify 通过，5601 格，四图单连通、障碍检查通过。R3 跨馆横道 y=51.5/80.9；更新离线基准和旧路径断言。venue 范围补充 data/nav_obstacles_C109.json 为中庭及南馆几何。依赖 M32 正式摊格和注册，南馆比例估算；未做官图逐墙叠图验收。
c9ffa44：python3 -m unittest discover -s tests -p 'test_m33*.py' 通过 1 项（17 组 Python/Node 对照，0.050s）。python3 scripts/agent_guard.py run-tests 未通过：with-pymupdf 的 test_m20_route_editor.py 报 FAILED，随后创建临时目录时报 Broker record capacity exhausted (8192/8192)，失败原因待隔离复查。M32 已有数据变更，尚未复验正式图、R3 和性能，不可提审。

## 测试计划
双端合成图覆盖缺图、版本过期、非法边、隔离、投影和障碍。正式数据核验四馆连通、R3 禁行、40 摊 500ms。执行 python3 scripts/agent_guard.py run-tests 并记录结果。
