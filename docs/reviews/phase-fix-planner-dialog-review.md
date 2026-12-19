---
phase: phase-fix-planner-dialog
specs:
  - specs/fix-planner-dialog
branch: test/integration
reviewed_commit: 3d9008f7c49832e16b47f651bcbdafb1d876616a
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-19T09:46:50+08:00
---

# Issue #3 · 规划设置弹窗

从 `origin/main` 的 `7fe7655` 切出 `fix/planner-dialog`，独立修复弹窗本体透明、关闭后残留布局和窄屏滚动穿透。保留原遮罩、预览流程、权重及规划算法。无新模块、接口或依赖。

## 提请核对

- 对照 [需求](../../specs/fix-planner-dialog/requirements.md) 和 [测试记录](../../specs/fix-planner-dialog/testing.md)，尤其关注关闭态 `.modal` 与原生 `dialog` 的样式优先级。
- 本地及 `351ba4f` 集成基线均通过全量 Python 回归 165/165。新增 3 项样式回归；Chrome 四种视口实测背景、滚动、预览、取消、保存、关闭及地图交互。窄屏为触摸仿真，未覆盖真机 Safari。
- 请 Claude 独立评审，本单不含其他工单的修复。
