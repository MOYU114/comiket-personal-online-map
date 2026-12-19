---
phase: phase-sheets-personal-only
scope: offline
scope_exempt:
  - backend/cloud_sync.py
  - backend/auth.py
specs:
  - specs/fix-sheets-personal-only
branch: test/integration
reviewed_commit: 53f90dc7e1659ba0b622fda62a15cd381857212b
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: workbuddy
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T01:03:24+08:00
---

# 个人 Google 表格同步

用户授权后仍看见不可用的历史目标，推送被拒绝。现在仅保留本人授权目标，未绑定时展示可用的新建或选表入口。新建写入当前清单，选表不触发写入，换表关闭自动推送，原文件不变。

范围说明：`backend/cloud_sync.py` 负责个人表格状态和读写；`backend/auth.py` 的账号重置需同步清除个人目标。独立存储快照和本地 CSV 保持可用。独立基于 main，无未合入依赖。

## 验证

详见 `specs/fix-sheets-personal-only/testing.md`。定向云盘 15、规划 24 项通过，双环境门禁通过。集成 374 项中通过 373，跳过 1。使用临时库与模拟 Google API。请关注重复升级、未绑定零请求、选表权限和换表后的自动推送。
