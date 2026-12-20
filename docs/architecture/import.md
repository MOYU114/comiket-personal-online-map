# 摊位导入

> 本文是 [架构总览](./README.md) 的分篇。新增或改动本领域的模块时，在这里补一段：写清模块文件、数据流，以及 Web 和离线端分别怎么做。

把想去的摊位加进清单的各种入口。以用户手动为主，见 [宪章](../constitution.md) 第 4 条。粘贴原文目前只在本地解析，这是现有设计，不是宪章要求。

- **M18（粘贴识别）**：使用 `static/core/booth_text_parser.js` 在本地按行提取展位、日程、名称与链接。`backend/booth_text_parser.py` 使用同一套黄金样例，`x_parser.js` 与 `x_fetcher.py` 为旧入口保留兼容默认值。Web 通过 `GET /api/booth-cells` 加载当前届公开格库，离线端读取打包资源。预览复用 `coords.js` 与 `cell_geometry.js`，仅保存时向 `POST /api/booths` 提交确认后的表单字段，链接抓取需单独触发。
- **M25（Web カタログ 粘贴批量识别）**：在 M18 之上增加 Web カタログ 专用识别层，按 circle.ms 链接/标签块切分，再用标签状态机提取サークル名、配置、執筆者名和链接；无法判定时回落到通用解析。`parseBoothTextMany` 返回批量结果，`parseBoothText` 保持只返回首条。不从链接或文本推断热度，Python 与 JS 共用同一组样例。
- **M14（清单导入）**：`backend/catalog_csv.py` 与 `static/core/catalog_csv.js` 解析チェックリスト和通用表，按活动日期、M8 格库和用户配色生成预览。Web 确认后经 `backend/db.py` 合并或覆盖，离线 `static/core/data_provider.js` 写入 SQLite。原始文件不落盘，额外列只取 HTTP(S) 链接。空展位标记为 `pending` 并排除出路线。两端共用 `tests/fixtures/catalog_golden.csv`。
- **X 链接与文本解析**：`static/core/x_parser.js`（与后端 `backend/x_fetcher.py` 规则对齐）在前端支持从 X 链接与手动粘贴文本中即时提取日程、展馆与展位号，用于离线与锁推兜底解析。
- **M10 / M19（AI 调研 Skill）**：`docs/skills/comiket-x-research/` 是可选的外部工具，脚本优先提取关注列表并按规则过滤，难例才交给 AI，且限速限量；结果仍经 M14 / M18 的确认流程导入，不直接写库。
