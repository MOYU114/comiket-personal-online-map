---
phase: phase-plan-m14-m16
specs:
  - specs/fix-x-parse-booth
  - specs/m14-circle-csv-import
  - specs/m15-map-first-editing
  - specs/m16-heat-weight-settings
branch: test/integration
reviewed_commit: 678046707e0db0d748f1c526e97602a15bfc6ea7
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-19T00:55:00+08:00
---

# Phase Plan-M14–M16 评审单（新需求 Spec 规划，纯文档）

## 提审范围（分支 `chore/plan-m14-m16-specs` `6780467`，基于 `main` `5a44151`）
jing 2026-12-18 提出的需求，整理为 4 份 Spec 四件套，并在 `specs/README.md` 登记：
1. **`fix-x-parse-booth`**：展位识别支持 `東1【ア31ab】`、`東１ホール ア31ab` 等写法，社团名支持 `「X」は、…に配置`，抓取失败分类报错（fxtwitter 看不到敏感账号时明确提示）。
2. **M14 `m14-circle-csv-import`**：兼容 Comiket カタログ チェックリスト CSV（字段依据官方公开仕様書），自动换算日期/展位/a·b/优先级，导入预览可改，无 X 账号可手动添加。
3. **M15 `m15-map-first-editing`**：地图为主的编辑（显示摊位格开关、点地图添加、地图卡片完成全部常用操作、框选批量），依赖 M12。
4. **M16 `m16-heat-weight-settings`**：规划权重可在设置里调，单个画师可手动定热度/档位，缺省值按归一化子分数取同日平均补齐（可选中位数 / 旧逻辑）。

建议实现顺序：fix-x-parse-booth → M14 → M16 → M15。

## 测试同步摘要
- 纯文档改动；`agent_guard.py check-spec` 4 个目录均 OK，`check-privacy` OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->
