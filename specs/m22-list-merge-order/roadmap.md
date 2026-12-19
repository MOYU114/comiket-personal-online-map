# M22 清单合并与插队排序 · Task Roadmap

分支 `feat/list-merge-order`（从最新 `main` 942e994 切出） · worktree `~/comiket-worktrees/feat-list-merge-order`

- [x] T1 需求与详细设计落盘（含用户追加的「两个要同步 / 列表顺序就是优先级顺序」）
- [x] T2 `static/core/route_editor_list.js`：`destinations` / `resolvePosition` / `apply` 纯函数
- [x] T3 合并表 HTML 与事件委托：7 个主列 + 可折叠次要列，保留两张表全部交互
- [x] T4 `static/route_editor.css`：桌面 / 1440px / 375px 样式与移动端标签页适配
- [x] T5 `app.js` / `index.html` / `mobile.js` / `route_editor_ui.js` 接线（公共文件 ≤120 行/文件）
- [x] T6 弹窗「移至」文案统一 + 当前位置 + 共享目的地
- [x] T7 补测试：插队顺延、首尾、跨天、已买项、与确认动线交互、三处顺序同步
- [x] T8 全量单测 + 浏览器 1440px / 375px（Web 与离线桥接）实测截图
- [x] T9 `docs/design/architecture.md`、`specs/README.md`、`testing.md`、`README.md` 同步
- [ ] T10 合入 `test/integration`，同次推送带 `docs/reviews/phase-m22-review.md`（`scope: editor`、READY_FOR_REVIEW、`reviewed_commit` 为特性分支提交）

> 执行留痕：T1～T9 均在特性分支完成后一次提审；T10 只做集成与提审，不碰 `main`、不改 `supervisor_signoff`。

- [x] 第 1 轮：简化顺序格、双端首屏、底图事件、位次与编辑器回归；重截六图。
