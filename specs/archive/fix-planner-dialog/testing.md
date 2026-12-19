# 测试：规划设置弹窗（Issue #3）

## 回归场景

- 基线与修复后：Chrome + Playwright，使用 10 个虚构摊位、展馆分图和路线。复核原单 1060 × 670 视口，并在手机窄屏从「路线」页打开。
- 检查弹窗本体与 `::backdrop` 的计算背景色；切换参数组、拖动滑块、滚动到底、重新打开后再次检查。确认长内容可滚动且按钮可见、可操作；窄屏触摸滑到底后再向上滑动，比较背景页的 `window.scrollY`。
- 核实预览前 10 名、取消后不写入、保存并应用后刷新路线且重开保留设置；初始与关闭后无弹窗布局框，地图能接收操作。

## 本地执行记录（2026-12-19）

分支 `fix/planner-dialog`，基线 `7fe7655`，实现提交 `8715e04029c76efbc13c7b4d98bed4d9b8cf268e`。

| 命令 | 结果 |
| :--- | :--- |
| `python3 -m unittest discover -s tests -p 'test_m16_heat_weight_settings.py' -v` | 16/16 通过；含新增 `TestPlannerDialogStyles` 3 项：实色背景与回退、关闭态隐藏、正文纵向滚动隔离。各项均先验证能检出对应缺陷。 |
| `python3 -m unittest discover -s tests -p 'test_mobile_ui.py' -v` | 5/5 通过 |
| `python3 -m unittest discover -s tests -v` | 165/165 通过，29.835 秒，无失败或跳过 |
| `node --check` 分别检查 `static/app.js`、`static/mobile.js` 和 `static/core/` 下的 `map_viewport.js`、`coords.js`、`router.js`、`data_provider.js` | 6/6 通过 |
| `python3 scripts/agent_guard.py` 分别执行 `check-branch`、`check-spec specs/fix-planner-dialog`、`check-privacy`；`git diff --cached --check` | 全部通过 |

## 浏览器实测

Playwright 1.62.1 + Chrome 159，本地应用及临时 SQLite 数据库，10 个虚构摊位，東 1・2・3 分图。手机为 Chrome 触屏仿真，入口为「路线 → 规划设置」。未连接线上服务。

- **基线**：1060 × 670 和 320 × 568 均复现背景 `rgba(0, 0, 0, 0)`。初始和取消后 `open=false` 但仍为 `display: flex`，切至摊位基础分后取消仍有 860 × 603 / 320 × 511 的布局框。
- **修复后**：桌面 1060 × 670、1440 × 900，手机 320 × 568、390 × 844 均通过。打开、切换四组参数、拖动、滚动及重开时本体为 `rgb(255, 255, 255)`，遮罩仍为 `rgba(15, 23, 42, 0.45)` 和 `blur(2px)`。截图确认标题、说明、默认值、预览、底栏均有实底，无横向溢出。
- **滚动**：「摊位基础分」正文可视高度 / 内容高度分别为 496/616、616/616、350/1179、572/1144 px。长内容能滚至最后一项，底栏始终可操作。320 × 568 触摸拖动权重 0.45 → 0.85，滑到底后再上滑，背景页位移由对照组的 904 px 降至 0；取消后仍为 0.45。
- **交互**：每个视口均验证 3 次预览、1 次保存。预览显示前 10 名及热度变化，取消不写入；保存中位数策略与 0.75 权重后重新请求路线，10 项顺序及热度与预览一致，重开读回新值。初始及取消、保存、关闭按钮、Esc、点击遮罩后均为 `display: none` 且无布局框，返回地图可缩放、复位。

## 集成验证（2026-12-19）

将 `9a0eb39196cf708b1f6cb6fabed62d2e451b714a` 试合入 `test/integration` 基线 `351ba4f`，`python3 -m unittest discover -s tests -q` 通过 165/165，无跳过；`git diff --cached --check` 通过。随后仅更新本记录及索引，提审提交见 `phase-fix-planner-dialog-review.md`。
