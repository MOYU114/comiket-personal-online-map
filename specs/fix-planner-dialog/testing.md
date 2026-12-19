# 测试：规划设置弹窗（Issue #3）

## 计划

- 基线与修复后：Chrome + Playwright，使用 10 个虚构摊位、展馆分图和路线。复核原单 1060 × 670 视口，并在手机窄屏从「路线」页打开。
- 检查弹窗本体与 `::backdrop` 的计算背景色；切换参数组、拖动滑块、滚动到底、重新打开后再次检查。确认长内容可滚动且按钮可见、可操作；窄屏触摸滑到底后再向上滑动，比较背景页的 `window.scrollY`。
- 核实预览前 10 名、取消后不写入、保存并应用后刷新路线且重开保留设置；初始与关闭后无弹窗布局框，地图能接收操作。
- 执行针对性回归、`python3 -m unittest discover -s tests -v` 以及 `scripts/agent_guard.py` 的 `check-branch`、`check-spec specs/fix-planner-dialog`、`check-privacy`。

## 执行记录

待本地验证后记录实现提交及实测结果。
