# M25 测试计划

## 计划
- Python/Node 同构黄金样例：KS' Works、多个社团连续粘贴、缺執筆者名、无 ab、西/南馆、乱序空行。
- 回归 M18 通用粘贴、来源行号、容错警告、无联网行为。
- 执行 `python scripts/agent_guard.py run-tests` 与 `python scripts/agent_guard.py check-submit`。

## 记录
- Round 2 reviewed_commit：`139e7c2e456d737d3cd185f4c41795282dbc33df`
- Round 1 修复提交：`f60470dc98`
- `PYTHONPATH=. python tests/test_m18_manual_paste_import.py`：11/11 通过。
- `python scripts/agent_guard.py run-tests`：with/without pymupdf 两套均通过，40 个测试模块。
- 新增回归：KS' Works Web Catalog、circle.ms 链接、多社团（含无空行与 Py/JS parity）、缺执笔者页面项、全角配置行、西馆/南馆空结果、空行过滤。
- CI without-pymupdf：本地以 `COMIKET_PERF_STRICT=1` 等价门禁重跑通过；Round 1 的失败判定为性能抖动，代码修复后两套测试均绿。
