---
phase: phase-m20-p1-p2
specs:
  - specs/m20-route-editor
branch: feat/m20-route-editor
integration_branch: test/integration
reviewed_commit: e958ce145e6f92550b2aea3cc4bac94651efa21f
round: 1
status: READY_FOR_REVIEW
tests_synced: true
spec_partial: true
supervisor_signoff: PENDING
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T11:36:03+08:00
---

# M20 动线编辑 · 第 1～2 期

**前置依赖：请先在看板合入 [M21](phase-m21-review.md)，再合入本单。** 功能分支已包含 M21 R1 `d2718e731037944c1196c21c0e7a56d5c1fefda4` 的展位版本、届次与移日逻辑。请按 `git diff d2718e7..e958ce1` 审查 M20 增量。若前置版本变动，需先复核并重跑联调。本单不修改 M21 的规格、用例或评审结论。

## 交付与复核点

- 第 1 期：列表和地图共用按日草稿，支持撤销、取消、差异预览、显式确认；兼容旧手排，按用户独立保存左右行偏好。确认前不替换导航、导出或同步使用的计划。
- 锁绑定有向相邻站和 M13 具体走法。整链移动、显式解锁；锁定端点不能直接改日或移动。越序打卡、外部删除或路网变化导致锁失效时保留原锁，停止错误引导和导出。
- 第 2 期：热度、严格等级、最短步行按全天或选中连续组生成一次。勾选与起止连选可叠加，保留空档与已买站，复核各组出入口、高峰计时及不可达组回退。
- Web 与离线 SQLite 原子确认。请重点复核跨日并发、过期草稿、M5 临时建议还原、M16 权重预览、旧库自动补 C109 后的清单与站序。接口见 [API](../api.md)，模块见 [架构](../design/architecture.md)。本次无依赖变更。沿用原功能分支 `7b2aaa0` 的规格随实现提审约定。

## 实测与分期边界

- 实现与用例 `949bf6c`，集成基线 `caf2d27`。`M21_BROWSER=1 python3 -B -m unittest discover -s tests -q` 功能分支、暂合集成树各 **260/260** 通过，均零跳过。`e958ce1` 仅补充设计及实测记录。
- `node tests/m20_browser.js` 两次均通过 1440px Web 与 375px 断网离线桥接；`node tests/test_js_router_parity.js` 两次均为 11 对路径、9 站、2019 米。JS 语法、分支、隐私、Spec 和差异检查通过。均使用虚构账号和清单。详见 [测试记录与截图](../../specs/m20-route-editor/testing.md)。
- 离线端为 Chrome 模拟 Capacitor 插件接真实 SQLite，未跑真机、真实 GPS 或云同步。旧表与 CSV 仅承载清单、站序，不承载锁和偏好。
- **分期未完，请勿归档**。第 3～4 期的手绘、泳道、局部通行规则、探索与实走记录不在本单内。见 [交付顺序](../../specs/m20-route-editor/roadmap.md)。
