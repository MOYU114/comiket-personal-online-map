---
phase: phase-m25
scope: import
specs:
  - specs/m25-catalog-paste
branch: feat/m25-catalog-paste
reviewed_commit: 7bf1470b95b5dd26e260331adb1575890809fd45
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T21:05:00+08:00
---

## 变更摘要
- 新增 Comiket Web カタログ复制文本识别，支持标签字段、circle.ms 链接、曜日映射及 booth_cells 精确展位。
- 新增 `parseBoothTextMany` / `parse_booth_text_many` 多社团解析 API；单条入口保持兼容并回退旧通用解析。
- 空字段保留给现有确认表修改，未加入联网抓取、AI 或热度猜测。
- Python/JS 同构测试覆盖 KS' Works、多社团、缺执笔者、馆区块编号、无半格与空行过滤。

## 验证
- `python tests/test_m18_manual_paste_import.py`：10/10 通过。
- `python scripts/agent_guard.py run-tests`：with/without pymupdf 两套均通过，40 个测试模块。
- 评审基线为特性分支最新实现提交 `c4f0019`；未操作 main。
