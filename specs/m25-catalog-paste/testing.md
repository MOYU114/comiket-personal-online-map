# M25 测试计划

## 计划
- Python/Node 同构黄金样例：KS' Works、多个社团连续粘贴、缺執筆者名、无 ab、西/南馆、乱序空行。
- 回归 M18 通用粘贴、来源行号、容错警告、无联网行为。
- 执行 `python scripts/agent_guard.py run-tests` 与 `python scripts/agent_guard.py check-submit`。

## 记录
- 实现提交：`d83b1c7fba`
- `PYTHONPATH=. python tests/test_m18_manual_paste_import.py`：10/10 通过。
- `python scripts/agent_guard.py run-tests`：with/without pymupdf 两套均通过，40 个测试模块。
- 新增回归：KS' Works Web Catalog、circle.ms 链接、多社团、缺执笔者、西馆/无半格、空行与过滤项。
