---
phase: phase-plan-m20
specs:
  - specs/m20-route-editor
branch: test/integration
reviewed_commit: 0239aa71dff0fac3b25eeb536259f625221b34a4
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T10:12:45+08:00
---

# M20 动线编辑 · 纯需求与设计评审

[需求方案单](../../specs/m20-route-editor/requirements.md) · [交互与寻路设计](../../specs/m20-route-editor/design.md) · [分期](../../specs/m20-route-editor/roadmap.md) · [验收计划及回归记录](../../specs/m20-route-editor/testing.md)

## 本次范围

纯需求提审。需求分支 `chore/plan-m20-route-editor` 已同步主线 `9828032`，相对该基线只增加 M20 四份文档与总索引的一行。保留活跃 Spec 供后续开发，无应用、依赖、数据或部署修改。集成分支同时同步了主线已完成的弹窗修复文档归档。已有其他评审单不在本次范围。

1. 四种策略只生成草稿，允许手排，确认后固定。锁定有向相邻路径 A → B 的方向、途经点和实际走法，支持整段移动和连续锁链。
2. 多选 3、4、5、10、11、12、17、18 自动识别三组，分别重排，未选区间保持原路，不跨断点连线。
3. 默认左行，支持全局右行优先。改走法时先画双向泳道，按画师对单选，多点拖拽按方向吸附，自动补齐合法拐弯。
4. 探索优先选择未走通道，显示额外里程和时间，允许继续手调。实走记录来源与候选评分为设计建议。

## 验证

需求分支 `1977d72` 和集成版本 `26969ae` 各通过 165 项现有单测及 JS 路由一致性验证。最终需求提交 `0239aa7` 仅同步测试留痕。见 testing.md 的分组试算、东馆示例与 22 个待实现验收场景。

## 独立评审意见

待 Claude 评审。重点检查部分选中锁链、断开的多组选区、定向吸附以及实走记录和计划去重的区别。

## 修订记录

待首轮意见。
