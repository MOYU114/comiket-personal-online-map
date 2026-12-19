# M27 测试记录

## 计划
- Python 全量 `scripts/agent_guard.py run-tests`
- 门禁 `scripts/agent_guard.py check-submit docs/reviews/phase-m27-review.md`
- 浏览器真实应用：1440px 收起/展开，检查左右卡片上沿；375px 检查 M24 默认收起与展开。
- JS/DOM：默认折叠、展开后门选择、确认/取消可见、清单滚动容器和 panel 对齐断言。

## 执行
- M27 结构回归：`python3 tests/test_m27_desktop_gate_fold.py -v`，3/3 通过。
- JS 语法：`node --check static/core/hall_entrances.js`，通过。
- 真实应用截图已生成：`design/desktop-collapsed.png`（1440x960）、`design/desktop-expanded.png`（1440x960）、`design/mobile-375.png`（375x812）。
- 全量 run-tests 与 check-submit 待最终提交前执行。
