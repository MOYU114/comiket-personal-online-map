---
phase: phase-m39-m37-m34
specs:
  - specs/m39-remove-venue-doors
  - specs/m37-user-route-first
  - specs/m34-route-endpoints
branch: test/integration
scope: editor
reviewed_commit: 9330a3c71f9b72b6b7ffef72408a3143cf0d0389
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: gemini
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-20T15:05:00+08:00
screenshots_exempt: 后端接口与动线编辑流程联合评审，浏览器 375px/1440px 回归已纳入 CI
---

# M39 / M37 / M34 联合提审

## 实现摘要

- 保留 M39 去固定馆门逻辑与 M37 用户站序优先编辑。
- 保留 M34 起点、终点、空清单和跨馆路线接口。
- 统一已存票种、起终点与动线编辑版本的上下文，修复非默认票种下添加途经点和拖拽控制线触发 409 的问题。

## 验证

- python3 -m unittest tests.test_m20_route_editor tests.test_m29_waypoints tests.test_m34_endpoints tests.test_m37_route 通过。
- 真实 HTTP 回归覆盖 GET /api/route、连续 POST /api/route/preview（途经点与控制点）和 POST /api/route/confirm，已确认 am 票种全程 200，确认后重读保留途经点。
- 赛道 A 双环境 GitHub CI 已通过。

#### 功能截图

本阶段浏览器 375px 与 1440px 回归由 CI 运行，未附本机截图。
