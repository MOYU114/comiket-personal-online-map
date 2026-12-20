---
phase: m42
specs:
  - specs/m42-viewport-sync-layout
branch: test/integration
reviewed_commit: d56905e1e62c2739aa3482b8fd1c4eb08364ba41
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-20T18:38:17+08:00
---

# M42 独立审核记录：桌面齐屏三区布局 + 右侧清单独立滚动 + 地图/清单双向联动高亮

## 1. 审核基线与合并同步
- 实现提交：`fc16d438f327bf9e0536acd42fb25866672f5af3`（Codex 实现，GitHub Actions 双环境 CI `50613859391` 全绿）。
- 审核方同步最新 `origin/main`（`3a623c2`）无冲突合入：`d56905e1e62c2739aa3482b8fd1c4eb08364ba41`。

## 2. 逐项核查结果
1. **桌面齐屏三区锁高（`>= 1141px`）**：`static/panel_resizer.css` 将外层锁定在视口高度内，顶部导航 + KPI 固定，`.workspace` 占满剩余高度，左右两栏底部与视口下沿齐平，无外层多余滚动；`<= 1140px` / `375px` 移动端完全不受影响。
2. **右侧独立滚动 & 隐藏非编辑态空「动线」列**：`#listContainer` 内部独立滚动、表头吸顶、滚动时左侧地图纹丝不动；`static/core/route_editor_list.js` 在非编辑态隐藏 `.col-edit` 并同步调整 `colspan`，进入动线编辑态恢复显示。
3. **地图 ↔ 清单双向联动与柔和高亮**：
   - 左→右：点地图摊位更新 `ui.selectedBoothId`，仅滚动 `#listContainer` 居中并加柔和高亮与脉冲提示；若被筛选隐藏，顶部显示轻提示条（使用 `textContent`，无 XSS）并支持一键「切回全部并定位」。
   - 右→左：点右侧行空白区同步聚焦地图，且 `openBoothPopover(id, { revealList: false })` 防止死循环重居中。
   - 双向 Hover：悬停加 `.is-hovered` 微亮，不触发滚动或重排；无内联 `onclick=`。
4. **真 Chrome 独立复测（基于合入 `main` 后的 `d56905e`）**：
   - `tests/m40_panel_resizer_browser.js`：`PASS M40 real pointer drags, persistence, reset, layout, editor and mobile hide`
   - `tests/m42_viewport_sync_browser.js`：`PASS M42 desktop viewport lock, independent list scroll, bidirectional selection, hidden notice, hover sync and mobile layout`
   - `node --check static/app.js static/core/route_editor_list.js`、`check-spec`、`check-privacy`、`check-review`：全部通过。

## 3. 审核结论
代码克制、复用现有 M40 与 `focusBooth` 链路、无安全/CSP 违规、M40 与 M42 真 Chrome 回归全部通过，准予合入 `main`。

### 主管终审 · 走 GitHub PR（2026-12-20 18:38 开单）
合入脚本把本单做成 PR（分支 `merge/phase-m42`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
