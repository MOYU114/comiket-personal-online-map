# 文档 · README 改写为中文用户指南 — 测试文档

纯文档改动，无代码变更。

| 编号 | 检查项 | 方法 | 结果 |
| :--- | :--- | :--- | :--- |
| TD-1 | README 与 docs 中的相对链接都指向存在的文件 | 脚本提取 Markdown 链接并检查路径 | 见下方记录 |
| TD-2 | 按钮名称与 `static/index.html` 一致 | 逐条对照 | 见下方记录 |
| TD-3 | 隐私红线 | `python3 scripts/agent_guard.py check-privacy` | 见下方记录 |
| TD-4 | 全量单测不受影响 | `python3 -m unittest discover -s tests` | 见下方记录 |

## 执行记录
