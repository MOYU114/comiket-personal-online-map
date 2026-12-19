# M33 测试记录
c9ffa44：python3 -m unittest discover -s tests -p 'test_m33*.py' 通过 1 项（17 组 Python/Node 对照，0.050s）。python3 scripts/agent_guard.py run-tests 未通过：with-pymupdf 的 test_m20_route_editor.py 报 FAILED，随后创建临时目录时报 Broker record capacity exhausted (8192/8192)，失败原因待隔离复查。M32 已有数据变更，尚未复验正式图、R3 和性能，不可提审。

## 测试计划
双端合成图覆盖缺图、版本过期、非法边、隔离、投影和障碍。正式数据核验四馆连通、R3 禁行、40 摊 500ms。执行 python3 scripts/agent_guard.py run-tests 并记录结果。
