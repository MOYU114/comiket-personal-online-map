---
phase: phase-plan-m20
specs:
  - specs/m20-route-editor
branch: test/integration
reviewed_commit: e6c7808b4065b1f896c4de7b0070d77826f422fc
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T09:53:41+08:00
---

# M20 动线编辑 · 纯需求与设计评审

[需求方案单](../../specs/m20-route-editor/requirements.md) · [交互与寻路设计](../../specs/m20-route-editor/design.md) · [分期](../../specs/m20-route-editor/roadmap.md) · [验收计划及回归记录](../../specs/m20-route-editor/testing.md)

## 本次范围

`chore/plan-m20-route-editor` 从 `origin/main` 的 `7fe7655` 切出，仅修改 M20 四份 Spec 和 `specs/README.md`。本次登记需求，保留活跃 Spec 供后续实现，不依赖其他待审功能，无应用、数据、依赖或部署修改。

- 每日路线由用户确认后固定。四种策略只生成草稿，支持全天和连续区间。第 5～8 站可以单独重排，需核对进出衔接、锁定站和下游到达时间。
- 从重合路线中单选相邻画师对，支持多个可移动的途经点，重排不可静默丢失绕行。探索优先在额外步行预算内按不同摊区计覆盖。
- 用户选择全局左行优先或右行优先，双向分线。局部选区不限制全局偏好。单纯换侧不改变站序、实际距离和手动绕行。已知的局部指示、单行和禁行优先。
- 首次预选左行、单站锁、首版连续区间与探索多走 20% 均为产品建议，仍可调整。

## 验证

`4eddf96` 需求分支上原有单测 162 项通过。`b1e10b5` 集成基线和合入文档后 `fba21f2` 均通过原有 165 项，三次均通过 JS 路由一致性核对。`e6c7808` 只补充回归留痕和分期验证安排。详见 `testing.md`。M20 的 7 项验收条件和 18 个场景为后续实现的测试计划。

## 独立评审意见

待 Claude 评审。请重点检查全局偏好与局部操作的范围、草稿隔离、重排后的手动路径保护及探索预算的可验证性。

## 修订记录

待首轮意见。
