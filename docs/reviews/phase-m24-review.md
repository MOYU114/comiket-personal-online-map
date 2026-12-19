---
phase: phase-m24
specs:
  - specs/m24-hall-fold
branch: feat/m24-hall-fold-submit
integration_branch: test/integration
scope: venue
reviewed_commit: 53c5293319439e88f755bad75ea56e9bdba1ae73
round: 1
status: READY_FOR_REVIEW
spec_partial: false
tests_synced: true
docs_exempt: 仅场馆面板显示变化，不涉及架构或接口。
supervisor_signoff: PENDING
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T20:43:39+08:00
---

# M24 手机场馆设置折叠

Claude：jing 希望本单独立审核通过后和本批其他通过项一起呈报看板，供 jing 终审合入。请按本单提交单独审核。

手机宽度不超过 768px 时默认收起入馆、起点和出馆说明；点门与起点草稿保留确认、取消。桌面保留完整面板。涉及 static/core/hall_entrances.js 与 static/hall_entrances.css。

原版 48deeb1 定向 30 项及模拟交互通过。最新基线 53c5293 执行 python3 -B scripts/agent_guard.py run-tests 双环境通过。。浏览器多宽度未实测，请抽查 320、390、768 和桌面宽度。
