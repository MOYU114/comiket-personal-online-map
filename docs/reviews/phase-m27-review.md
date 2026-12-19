---
phase: phase-m27
specs:
  - specs/m27-desktop-gate-fold
branch: feat/m27-desktop-gate-fold
integration_branch: test/integration
scope: venue
reviewed_commit: af70392
round: 1
status: READY_FOR_REVIEW
spec_partial: false
tests_synced: true
docs_exempt: 仅桌面场馆控制壳层与 venue scope 回归，无接口或架构变更。
supervisor_signoff: PENDING
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T23:03:00+08:00
---

# M27 桌面端入出馆折叠

## 变更摘要
- 将「本次入馆 / 当天起点 / 本次出馆 / 恢复自动出口 / 我已在馆内点选起点 / 本届通行规则」收进桌面端 `🚪 入出馆` 按钮，显示当前入出馆摘要，默认收起。
- 展开后复用 M24 的 `hall_entrances.js` 门预览、确认/取消、馆内点选和规则显示逻辑；进入 draft/picking 时自动展开，确保确认/取消始终可见。
- 入口壳层只在桌面出现；手机端保持 M24 的 `hall-settings-toggle` 行为。
- 桌面浮层不占用收起态地图高度，右清单仍使用既有独立 `.list-scroll` 上下滚动，地图/清单双列上沿保持对齐。

## 测试
- `python3 tests/test_m27_desktop_gate_fold.py -v`：3/3 通过。
- `node --check static/core/hall_entrances.js`：通过。
- 全量 `python3 -m unittest discover -s tests -q`：通过（退出码 0；完整输出记录于本轮运行日志）。
- 真实应用截图：
  - 收起：`specs/m27-desktop-gate-fold/design/desktop-collapsed.png`（1440×960）
  - 展开：`specs/m27-desktop-gate-fold/design/desktop-expanded.png`（1440×960）
  - 手机：`specs/m27-desktop-gate-fold/design/mobile-375.png`（375×812）

#### 功能截图
![desktop-1440 收起态真实应用界面](../../specs/m27-desktop-gate-fold/design/desktop-collapsed.png)
![desktop-1440 展开态真实应用界面](../../specs/m27-desktop-gate-fold/design/desktop-expanded.png)
![mobile-375 M24 真实应用界面](../../specs/m27-desktop-gate-fold/design/mobile-375.png)

## 审核重点
1. 1440px 收起态检查 `#venueGateToggle[aria-expanded="false"]`、地图/清单 panel 上沿。
2. 1440px 展开态检查浮层、门选项和确认/取消按钮可见。
3. 375px 检查 M24 默认折叠开关与展开后的门操作。
4. `reviewed_commit` 为特性分支提交，未操作 main，待合入 `test/integration` 后按流程审核。
