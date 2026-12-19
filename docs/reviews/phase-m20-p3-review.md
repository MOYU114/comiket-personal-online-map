---
phase: phase-m20-p3
specs:
  - specs/m20-route-editor
branch: feat/m20-editor-ui
integration_branch: test/integration
scope: editor
reviewed_commit: 7d353b247acaceacfc5a3e482d1d7387749bd69c
round: 1
status: READY_FOR_REVIEW
spec_partial: true
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T15:45:00+08:00
---

# M20 动线编辑 · 第 3 期（全屏编辑弹窗、拖拽绕行、泳道与地图叠加）

## 1. 提审范围与依赖

- **功能分支基线**：`feat/m20-editor-ui` 从 `origin/main`（`51145e7`）切出，本单审核最新提交 **`7d353b247acaceacfc5a3e482d1d7387749bd69c`**。前序提交：`06cb0de` 第 3 期规格与验收条件，`e262652` 功能实现，`09707f3` 实测与截图，`c1e318a` 浏览器测试兼容分馆面板隐藏起点下拉，`7d353b2` 暂合集成实测记录。
- **依赖与合入顺序**：按主管指示，不等 `fix/hall-entrances` 合入 `main` 先提审。`test/integration` 当前同时含 hall 修复（`2101a1c`）与 M17 PWA Phase 1；暂合时仅 `static/index.html` 的 CSS 引用处发生冲突，已同时保留 `offline.css`、`hall_entrances.css` 与 `route_editor.css`。后续 M20 第 3 期与 hall 修复哪边后合入 `main`，由后合入的一方 rebase（主管 2026-12-19 指示）。功能分支本身不包含 hall 实现。
- **scope**：`scope: editor`。相对 `origin/main` 的公共文件改动行数均低于 120 行上限：`static/app.js` 8 行、`static/index.html` 31 行、`static/styles.css` 0 行；编辑弹窗与叠加样式全部放在新文件 `static/route_editor.css`。未修改 `data/event_config.json`、`backend/router.py`、`static/core/router.js`、`static/core/map_viewport.js`、`static/core/data_provider.js`。
- **规格**：`specs/m20-route-editor/{requirements,design,roadmap,testing}.md` 已同步第 3 期 P3-AC1～P3-AC6；`docs/api.md` 增加 `manual_paths` / `waypoints` 说明；`docs/design/architecture.md` 更新 M20 第 1～3 期模块说明。`tests_synced: true`。

### 变更清单

1. **全屏编辑弹窗与手机底部抽屉（P3-AC1）**：`static/core/route_editor_ui.js` 打开 `#routeEditorModal` 全屏弹窗，把地图、草稿条、编辑控件与站序列表移入弹窗（桌面左地图、右 390px 侧栏；≤767px 地图在上、46dvh 底部抽屉可折叠）；主页面不保留编辑面板，关闭/取消/保存/Esc 后恢复原占位与地图。主页面 `#btnRouteEdit` 与列表调序仍可进入编辑。
2. **手绘途经点与吸附（P3-AC2）**：新增 `static/core/manual_route_editor.js` 与 `static/core/route_editor_map.js`。从 M13 导航图合并共线边得到可走泳道，拖动时实时吸附（拒绝落进摊位格内部）；`addWaypoint` / `moveWaypoint` / `removeWaypoint` 自动补齐直角拐弯并维护 `waypoints` 与完整 `pts`；支持地图点选或列表单选 A → B、拖动线段添加途经点、拖动圆点移动、逐点删除、双击删除与「恢复本段最短」。拖动中仅显示临时虚线预览，松手才提交只读预览；锁定段拦截改线。三个策略按钮只点击时生成初稿，不再自动重排，移除「探索优先」按钮。
3. **后端与离线同构校验**：`backend/route_plan.py` 与 `static/core/route_plan.js` 校验 `manual_paths`（当前顺序有向相邻站点、同图、2～64 点、0～100 有限坐标、轴对齐直角折线、途经点落在折线上且 ≤32 个），`_read` / `draft` 应用手绘段并随方案保存；`static/core/route_editor.js` 仅在存在手绘或显式传入路径时提交 `manual_paths`，`changes()` 把手绘变化计入待确认。
4. **摊位格与动线叠加（P3-AC3）**：显示摊位格或进入编辑时，按区块生成 Catalog 风格着色格路径（`editor-cell-block`），插入在用户摊位半格层与动线层下方；用户已选摊位继续用 Catalog 半格色/序号覆盖。主地图勾选「显示摊位格」也会即时渲染叠加。
5. **区块假名、泳道两侧与灰色隔断（P3-AC4）**：`manual_route_editor.js` 以格子级邻接为每条泳道两侧各生成一次区块假名（含侧道，同区块不重复）；地图叠加 `.lane-block-label` 标注左右/上下两侧区块，相邻区块间生成 `.block-separator` 灰色隔断格带。
6. **底图透明度（P3-AC5）**：`renderMap` 底图 `<image>` 读取 `ui.mapOpacity`，默认 `0.55`；「规划设置」新增 `#plannerMapOpacity` 滑块，实时写入 `localStorage`（`cmk_map_opacity`），主地图与弹窗地图共用，刷新后保持。
7. **双向分线显示（P3-AC6）**：编辑模式按 `preferred_side` 画双向平行示意线与方向箭头：左行优先时竖直通道左线 ↑、右线 ↓，横向通道上线 →、下线 ←；右行优先后成对交换。切换只重绘箭头/示意线，不重排站点、不改里程。单行、封路、隔离带、局部靠侧与出口/馆间连接未在本期自行建模，归 venue；编辑地图跳过 `.route-exit-seg`，弹窗摘要读取末站 `departure.label`（venue 字段）或旧 `route.exit.label`。
8. **测试与截图**：新增 `tests/test_m20_phase3.py`（几何/吸附/标签/隔断、后端手绘预览确认与校验、离线 Provider 往返、静态资产与 CSP 检查）、`tests/test_m20_phase3.js`（离线手绘队列/确认/清空与核心编辑器 payload）；扩展 `tests/m20_browser.js` 覆盖 1440px 与 375px 的弹窗布局、抽屉折叠、泳道分线切换、拖拽途经点/移动/删除/恢复最短、主地图摊位格叠加、透明度滑块与持久化。截图见 `specs/m20-route-editor/design/phase3-modal-1440.png`、`phase3-modal-375.png`（均使用虚构测试数据）。

## 2. 实测记录

使用虚构清单、临时账号与临时 SQLite；未使用真实数据。环境：Python 3.13.12、Node 22.22.2、Playwright 1.62.1（本机 Chrome，安装在临时目录并通过 `NODE_PATH` 指定）。

| 命令 | 结果 |
| --- | --- |
| `python3 -B -m unittest discover -s tests`（功能分支 `7d353b2`，不装 PyMuPDF） | **264 项通过，0 失败，8 跳过**（PDF 依赖测试按设计跳过） |
| `PYTHONPATH=/tmp/pymupdf python3 -B -m unittest discover -s tests`（功能分支，装 PyMuPDF） | **264 项通过，0 失败，1 跳过** |
| `NODE_PATH=… node tests/m20_browser.js`（功能分支） | `1440px HTTP + SQLite OK`、`375px Capacitor bridge + SQLite OK`、`1440px phase3 modal/lanes/waypoint/opacity OK`、`375px phase3 modal/lanes/waypoint/opacity OK`；离线端无 `/api/` 请求 |
| `python3 -B -m unittest discover -s tests`（`test/integration` 暂合树 `0852f74`，含 hall `2101a1c` 与 M17 PWA，不装 PyMuPDF） | **296 项通过，0 失败，9 跳过** |
| `NODE_PATH=… node tests/m20_browser.js`（`test/integration` 暂合树） | 同上四项全部 OK（关闭浏览器后服务端断开的 BrokenPipe 日志属正常退出噪声） |
| `node --check` 检查 `static/app.js`、`static/core/manual_route_editor.js`、`static/core/route_editor_map.js`、`static/core/route_editor_ui.js`、`static/core/route_editor.js`、`static/core/route_plan.js`、`tests/m20_browser.js`、`tests/test_m20_phase3.js` | 全部通过 |
| `python3 -B scripts/agent_guard.py check-branch` / `check-spec specs/m20-route-editor` / `check-privacy` | 全部 OK |

详细实测与新增回归覆盖见 [specs/m20-route-editor/testing.md](../../specs/m20-route-editor/testing.md)。

## 3. 请 Claude 重点核对

- **弹窗与响应式**：桌面左地图右草稿栏、375px 底部抽屉；主页面无编辑面板；保存/取消/关闭/Esc 后地图与列表回原位；旧草稿/切日/失败保留逻辑未回归。
- **手绘校验**：`manual_paths` 只接受有向相邻站点、同图、轴对齐折线与落在折线上的途经点；Python 与离线 Provider 同构；省略/显式 `[]` 与保留相邻手绘段的语义；确认后重开保留、清除恢复自动最短。
- **拖拽交互**：地图点选/列表单选、线段拖出途经点、移动/删除/恢复最短、锁定段拦截、拖动中不写草稿；三策略只作初稿，切左右行不重排。
- **叠加与标签**：着色格在摊位半格与动线下方；吸附不落进摊位格；每条过道两侧区块假名只标一次（侧道也标）、同区块不重复；灰色隔断；透明度默认与持久化。
- **双向分线**：左行/右行切换只交换分线方向，不改站点顺序与里程；单行/封路/隔离带与出口/馆间连接仍归 venue，`data/event_config.json` 无本期新增。
- **与 hall/M17 暂合**：`static/index.html` 冲突仅 CSS 引用合并；`route_editor_map.js` 跳过 `.route-exit-seg`；`m20_browser.js` 起点选择用 `change` 事件兼容 hall 隐藏 `#entrySelect`；功能分支与暂合树测试均通过。
- **分期**：M20 第 4 期（探索优先、实走记录等）未做，`spec_partial: true`，请勿归档 `specs/m20-route-editor`。

## 4. Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
