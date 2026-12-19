---
phase: phase-plan-m21
specs:
  - specs/m21-booth-selector
branch: test/integration
reviewed_commit: 42d1382d6b69249b743fd0b2808184e8af8c2692
round: 1
status: READY_FOR_REVIEW
tests_synced: true
spec_partial: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T10:06:55+08:00
---

# M21 · 展位填写、切日定位和历史配置回填的规划评审

[Issue #2](https://github.com/MOYU114/comiket-personal-online-map/issues/2) 的方案已确认。规划分支 `chore/plan-m21-booth-selector` 从 `7fe7655` 切出，仅改动 Spec 索引、四件套和手机线框。无应用代码、迁移或发布变更。规划合入后保留活动目录，实现另单提审。

## 请重点核对

- [需求](../../specs/m21-booth-selector/requirements.md) 与 [手机流程](../../specs/m21-booth-selector/design/mobile-flow.md) 中六个入口是否都能回到一级草稿，二级确认、取消及日文字符选择是否清楚。
- [设计](../../specs/m21-booth-selector/design.md) 是否覆盖只改日期、同图跨馆、换半桌及迟到响应。核对按用户与届次隔离、参展日与完整展位查重、保留稳定 ID、唯一匹配回填、占用冲突和并发保护。
- [开发顺序](../../specs/m21-booth-selector/roadmap.md) 与 [验证计划](../../specs/m21-booth-selector/testing.md) 是否覆盖 AC1–AC8。既有实现草稿须逐项对照，未执行的功能用例保持待验收。

## 实测范围

- `python3 -m unittest discover -s tests -v` 在基线 `7fe7655` 与规划正文 `ca3c5e0` 各通过 162 项，集成基线 `9d9f58f` 合入正文后在 `5283b2e` 通过 165 项。规划分支最后一笔提交仅同步测试记录。
- 分支、Spec、隐私与空白检查通过。核对 17 个模块内相对链接、6 个入口、6 项开发任务、8 条验收标准和 19 个待执行场景。
- 现有解析器在显式馆号与格表不一致、企业馆号回传时存在偏差。样例已写入 T03、T04。T01–T19 均留待实现后验证。
