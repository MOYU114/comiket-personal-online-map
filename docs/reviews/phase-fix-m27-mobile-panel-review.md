---
phase: phase-fix-m27-mobile-panel
specs:
  - specs/fix-m27-mobile-panel
branch: fix/m27-mobile-panel
integration_branch: test/integration
scope: venue
reviewed_commit: eccfe7b250347ff7bea3b6a6fba724e5cddeb72c
round: 1
status: READY_FOR_REVIEW
spec_partial: false
tests_synced: true
docs_exempt: 仅场馆面板响应式挂载与点击，无接口变化。
supervisor_signoff: PENDING
reviewer: claude
implementer: workbuddy
release_revision: ""
release_url: ""
updated_at: 2026-12-19T23:19:04+08:00
---
# M27 手机场馆面板回归
#### 合入说明
手机地图页隐藏工具栏时曾连带隐藏入出馆面板。≤768px 将原节点移回场馆标签下，保持 M24 默认收起；桌面沿用 M27，点击外部收起，正在选门或点选时保留操作。仅场馆控制器变化，无数据迁移。建议在手机横竖屏切换时抽查。

`node tests/m27_mobile_panel_browser.js` 通过，覆盖触屏选门与按钮命中、馆内点选取消、768px 临界和桌面外部收起。`python3 scripts/agent_guard.py run-tests` 双环境通过。详见 specs/fix-m27-mobile-panel/testing.md。

#### 功能截图
![mobile-375 地图页场馆标签下默认收起](screenshots/phase-fix-m27-mobile-panel/mobile-375-map.png)

![mobile-375 选择另一入口后可确认或取消](screenshots/phase-fix-m27-mobile-panel/mobile-375-door.png)

![desktop-1440 浮层内展开入口清单](screenshots/phase-fix-m27-mobile-panel/desktop-1440-open.png)

![desktop-1440 点击右侧清单标题后收起](screenshots/phase-fix-m27-mobile-panel/desktop-1440-outside.png)
