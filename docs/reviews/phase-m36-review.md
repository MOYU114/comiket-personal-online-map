---
phase: phase-m36
specs:
  - specs/m36-offline-drafts
branch: test/integration
scope: offline
reviewed_commit: 679e1d293eac4611c8f13a9a5cd2021ca62fdbf0
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: gemini
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-20T15:05:00+08:00
screenshots_exempt: 离线草稿与联网恢复流程评审，375px/1440px 浏览器回归已纳入 CI
---

# M36 离线草稿联合提审

## 实现摘要

- 保持本地首画、离线草稿、票种变化重建和迟到响应隔离。
- 明确本地 route 与服务端 route 的边界，联网恢复先刷新服务端 edit.version，在线编辑不再发送前端本地哈希到 /api/route/preview。

## 验证

- python3 -m unittest tests.test_m36_assets tests.test_m20_editor_state tests.test_m21_offline tests.test_pwa_offline 通过 37 项。
- 新增回归确认在线状态下本地基线返回 ROUTE_BASELINE_REQUIRED 且不发请求。
- 赛道 C 双环境 GitHub CI 已通过。

#### 功能截图

本阶段浏览器 375px 与 1440px 回归由 CI 运行，未附本机截图。
