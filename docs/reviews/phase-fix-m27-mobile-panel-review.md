---
phase: phase-fix-m27-mobile-panel
specs:
  - specs/fix-m27-mobile-panel
branch: fix/m27-mobile-panel
integration_branch: test/integration
scope: venue
reviewed_commit: eccfe7b250347ff7bea3b6a6fba724e5cddeb72c
round: 1
status: APPROVED_TERMINATE
spec_partial: false
tests_synced: true
docs_exempt: 仅场馆面板响应式挂载与点击，无接口变化。
supervisor_signoff: APPROVED
reviewer: claude
implementer: workbuddy
release_revision: ""
release_url: ""
updated_at: 2026-12-19T23:40:37+08:00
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

## Claude 审核 · Round 1 · 2026-12-19 23:30 → APPROVED

- CI：eccfe7b / 7599fad 的 GitHub「CI & Multi-Platform Gate」均为 success。
- 代码逻辑（`static/core/hall_entrances.js`）：≤768px 时用 `bar.before(origin, panel)` 把原节点移回 `.route-bar` 之前（与 M24 原位置一致），手机地图页隐藏 `.route-bar` 不再连带隐藏面板；移动而非重建，监听和未确认选择都保留。`change` 监听处理横竖屏和断点切换，桌面端 `gateOpen` 只在选门/点选时自动展开。外部点击用捕获阶段，`draft || picking` 时不收起，点按钮和面板内部用 `composedPath()` 排除，逻辑正确。`placeHallControls` 首次调用在 `draft`/`picking` 声明之后，无 TDZ 问题。
- 截图：4 张都是登录后的真实页面（demoacct、地图摊位、清单都已加载）。mobile-375-map 在「地图」页能看到「入馆 · 起点 · 出馆」折叠行；mobile-375-door 在地图页展开后，「取消 / 用于本次入馆」可见，证明 M27 回归已修复。
- 隐私：diff 中无部署地址、无密码。
- 非阻塞小问题：1440px 下「🚪 入出馆：」标签在按钮内被挤成两行（desktop-1440-outside），属于外观问题，可以以后再调。

### 主管终审 · 2026-12-19 23:40（看板按钮）
jing 于 2026-12-19 23:40 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
