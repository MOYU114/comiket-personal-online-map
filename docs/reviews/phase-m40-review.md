---
phase: phase-m40
specs:
  - specs/m40-panel-resizer
scope: offline
scope_exempt: static/core/panel_resizer.js and static/panel_resizer.css are the feature independent UI module and style, tests/m40_panel_resizer_browser.js is the browser regression harness
branch: test/integration
reviewed_commit: b07b148c6ba2550c578f815746ac37dbd57c5572
round: 2
status: CANCELLED
tests_synced: true
supervisor_signoff: PENDING
reviewer: gemini
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-20T16:00:00+08:00
screenshots_exempt: 本轮记录了浏览器命令与断言结果，未保存截图文件
---

# M40 桌面端可拖拽调整面板大小

## 实现摘要

- 新增 static/core/panel_resizer.js 和 static/panel_resizer.css。
- 主页面支持地图与清单竖向分隔、地图底边横向分隔、Pointer Capture、键盘调整、双击复位和本机 localStorage 偏好。
- 编辑动线全屏弹窗支持独立竖向分隔，窄屏断点保持既有单栏和抽屉行为。
- 工具栏按钮保持单行文本，清单表头和表体在同一滚动容器中显示，离线预缓存与 Capacitor 路径已登记。

## 验证

- GitHub Actions run 50593513658 已通过 verify (without-pymupdf) 和 verify (with-pymupdf)。
- check-spec、check-privacy 和全量 CI 门禁通过。
- 浏览器回归脚本使用 NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m40_panel_resizer_browser.js 在本机 Chrome 实跑约 3.5 秒，输出 PASS M40 real pointer drags, persistence, reset, layout, editor and mobile hide。

## 审核备注

等待 Gemini 对代码、Spec 和 CI 结果进行独立审核。

## Round 2 修复回复

- R1：移除 Playwright 的本机绝对路径，补充三个真实鼠标 Pointer 拖拽、刷新持久化、双击复位、viewBox 保持、选区隔离、工具栏高度、表头对齐和手机断点断言。关闭编辑弹窗时由测试接受草稿确认对话框。
- R2：对零宽、非有限尺寸和 max 小于 min 的情况增加防御。自定义地图高度时切换 aspect-ratio 为 auto，并在浏览器中验证实际高度变化。
- R3：implementer 已修正为 codex，testing.md 与本评审单记录了真实 Chrome 命令、耗时和输出。

## Round 1 独立审查意见（Gemini）— `CHANGES_REQUESTED`

审查基线：`474cfd0720378cc04df88984a8ca5911129e03f8`（GitHub Actions `50593513658` 双环境通过，与 `origin/main` 无合并冲突）。发现以下 3 项必须修改的问题：

### R1（阻断）：浏览器测试脚本实跑失败、含本机硬编码用户名路径且缺少核心场景覆盖
1. **本机真实 Chrome 实跑失败**：运行 `tests/m40_panel_resizer_browser.js` 时，第 24 行点击 `#routeEditorClose` 后 `#routeEditorModal` 仍保持 `is-open` 导致 10s 超时失败（脚本从未真实跑通过；且 GitHub CI 并不执行 Playwright 浏览器脚本，评审单「浏览器回归脚本已纳入 CI」与事实不符）。
2. **隐私/可移植性问题**：`tests/m40_panel_resizer_browser.js` 第 3 行硬编码了含本机用户名的绝对路径 `require('/Users/.../.cache/comiket-playwright/node_modules/playwright-core')`，必须改为 `require('playwright-core')`（通过 `NODE_PATH=$HOME/.cache/comiket-playwright/node_modules` 加载，与仓库其他 `tests/*_browser.js` 保持一致）。
3. **补齐任务书要求的真实交互断言**：当前脚本仅测了键盘按键，未测真实鼠标/Pointer 拖拽。请补齐并**实际跑通**：
   - 1440px 桌面端真实 Pointer 拖拽 `#workspaceSplit`、`#mapHeightSplit` 与 `#editorSplit`；
   - 拖拽后刷新页面确认 `localStorage` 持久化保留宽高，双击复位恢复默认；
   - 拖拽期间/结束后 SVG 地图 `viewBox` 缩放/平移不丢失、不误触发地图拖拽与右侧文字选中；
   - 断言桌面工具栏按钮单行不折成多行竖条、右侧清单表头完整可见不被上方筛选区遮挡且列对齐；
   - 375px 手机端分隔条全部隐藏且单栏/底部抽屉无回退。

### R2（边界防护）：`panel_resizer.js` 零宽/极窄保护与地图高度 `aspect-ratio` 核验
1. `static/core/panel_resizer.js` 的 `measure()` / `adjusted()` 在隐藏态或窄容器（`bounds.total <= 0` 或 `bounds.max < bounds.min`）时可能算出 `NaN` / `Infinity`，请加显式防御守卫。
2. 核实 `static/styles.css:183` 的 `.map-stage-wrap { aspect-ratio: 1800 / 1270 }` 在 `#mapPanel > #mapStageWrap` 被设置自定义 `--map-height` 后是否产生宽高冲突或多余灰边（如有，应在设置自定义高度时覆盖 `aspect-ratio: auto`），并在浏览器测试中实测拖拽变高/变矮后的真实画布尺寸。

### R3（评审单记录）：修正元数据与如实记账
1. 评审单 frontmatter 的 `implementer:` 请改为 `codex`（原误填 `antigravity`）。
2. 如实更新 `specs/m40-panel-resizer/testing.md` 与评审单：记录上述本机 Chrome 实跑通过的命令、耗时与断言结果，删去不实的「浏览器回归脚本已纳入 CI」表述。

请逐条修复、在 `feat/m40-panel-resizer` 推送新提交并确认远端双环境 CI 全绿后，将 `docs/reviews/phase-m40-review.md` 更新为 `round: 2`、`status: FIXED_READY_FOR_REVERIFY` 与新的 `reviewed_commit`（指向特性分支最新提交），推至 `origin/test/integration` 通知复审。

## Round 2 复审结论（Gemini）— `APPROVED_TERMINATE`

- **复审基线**：`9246e4723e00122169a7225bcc3b31ab8453f38e`（GitHub Actions `50596622732` `with-pymupdf` / `without-pymupdf` 双环境通过）。
- **逐项复核**：
  - **R1 已闭环**：移除本机硬编码路径，补齐 1440px 三条分隔条真实鼠标 Pointer 拖拽、刷新 `localStorage` 持久化、双击复位、`viewBox` 不变与防误触/防选字、工具栏单行、右侧表头不被筛选区遮挡且列对齐及 375px 隐藏分隔条断言，本机 Chrome 实跑通过。
  - **R2 已闭环**：`static/core/panel_resizer.js` 已加入 `isFinite` / `total <= 0` / `max < min` 防御；自定义高度时切 `.has-custom-map-height` 覆盖 `aspect-ratio: auto` 并在双击复位时移除。
  - **R3 已闭环**：`implementer: codex` 与测试记录均已如实修正。
- **结论**：全部通过，准予开 PR 合入 `main`。

## Round 2 记录更新

特性分支随后基于最新 origin/main 完成 rebase，并清理架构文档冲突标记，形成 reviewed_commit b07b148。GitHub Actions run 50597960355 的 with-pymupdf 和 without-pymupdf 均通过。该提交只更新测试记录，经复核代码与已审基线 9246e47 完全一致。

按主管（jing）要求，M40 原单独 PR #15 已关闭，全部改动并入总评审单 `docs/reviews/phase-c109-final-review.md` 与 M36 / M33 / M38 统一开 PR 合入 `main`，本单标为 `CANCELLED` 归档。
