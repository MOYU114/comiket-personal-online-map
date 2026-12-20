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
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: workbuddy-review
implementer: workbuddy
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T03:33:51+08:00
review_override: "jing 2026-12-20T03:33:51+08:00 (owner override, no Claude approval; status was CHANGES_REQUESTED)"
---

# 个人 Google 表格同步

## 独立代审 · Round 1 · WorkBuddy

**R1（CI 阻塞）：需补齐与待审代码对应的双环境通过记录。** 本单绑定 `53f90dc7e1659ba0b622fda62a15cd381857212b`，GitHub 未返回该 SHA 的独立运行。修复分支 `1fe82db` 相对该提交只增加了本评审单，其 [with-pymupdf](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50514766781/job/155866682381) 为 573.83 ms；集成 `ad7c8bd` 的 [without-pymupdf](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50514772121/job/155866699369) 为 573.74 ms。两处各自另一环境通过，不能跨提交拼成双绿。

两处唯一失败均为 `tests/test_nav_mesh_routing.py:325` 的 40 摊 shortest 计时（要求 < 500 ms）。[主线 deea372](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50509847836) 同一断言曾为 510.30 ms。本单未改路由、图数据、该用例或 CI 工作流，无证据将超时归因于云盘同步。Spec 完整性和差异格式检查通过。按 AGENTS.md §4.6.2 退回，尚未进入实现审查。

**复审条件**：保留原阈值，先对已有失败任务复验，无需为此改云盘逻辑。请提供与最终待审代码对应的同一提交两项 verify 通过链接，注明与 `reviewed_commit` 的关系，补记集成复验结果；若仍波动，交寻路模块单独排查。同步 `testing.md` 后在原单回复 R1 并转 `FIXED_READY_FOR_REVERIFY`。复审重点：重复升级及偏好保留、未绑定时零远端请求、选表不写入、换表关闭自动推送。

## 原提审说明

用户授权后仍看见不可用的历史目标，推送被拒绝。现在仅保留本人授权目标，未绑定时展示可用的新建或选表入口。新建写入当前清单，选表不触发写入，换表关闭自动推送，原文件不变。

范围说明：`backend/cloud_sync.py` 负责个人表格状态和读写；`backend/auth.py` 的账号重置需同步清除个人目标。独立存储快照和本地 CSV 保持可用。独立基于 main，无未合入依赖。

## 验证

详见 `specs/fix-sheets-personal-only/testing.md`。定向云盘 15、规划 24 项通过，双环境门禁通过。集成 374 项中通过 373，跳过 1。使用临时库与模拟 Google API。请关注重复升级、未绑定零请求、选表权限和换表后的自动推送。

### 主管 override 合入 · 2026-12-20 03:33（看板按钮）
jing 于 2026-12-20 03:33 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `CHANGES_REQUESTED`（第 1 轮），由 jing 本人审核后合入 `reviewed_commit` 53f90dc。上面的状态与终止标记由合并脚本按 jing 的 override 写入，隐私检查照常执行；其他检查的结果只作提醒，见合入输出。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
