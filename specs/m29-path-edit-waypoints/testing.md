# M29 测试计划与实测

2026-12-20，基线 deea372，实现与测试 537b91a9a63db3c839dd7dd79573528dba482f04。最终提交与 CI、集成结果以 phase-m29-review.md 绑定的 SHA 为准。

- `python3 scripts/agent_guard.py run-tests`：with-pymupdf 45 个模块通过（35 秒），without-pymupdf 45 个模块通过（33 秒）。原性能阈值不变。`python3 -m unittest tests.test_m29_waypoints` 5 项通过，M20 独立回归 61 项通过。
- `NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m29_browser.js`：375×812、1440×900 均通过。真实本地服务，独立临时账号。第 2 站東1 カ-13a 至第 3 站カ-48a 从 y=45.50 上侧改经 y=56.35 下侧，各连续拖动十次，断言零可见点、零编号与站序不变。撤销重做、添加两个点、排序、恢复最短保留两点、保存重开、编辑备注、移标记、移段、删除后取消均通过。截图见 `docs/reviews/screenshots/phase-m29/`。
- 同图东1→东2、东2→东3、东7内部、西1→西2 校验真实路网和障碍。跨图跨日、非法停留、重复 ID、锁段和版本冲突拒绝。离线 SQLite 确认重开，核对备注、折线、距离、结束时间和 Markdown。旧 M20 输入只产生隐藏走法；M26 保留坐标断言并检查零显式点。

- M20/M26 原有路网、半格、吸附、碰撞及性能阈值不变。三图同图跨厅通过，跨图、跨日期、锁段修改、无路和失效点拒绝，Python 与离线 JS 使用相同样例。
- 复现カ区上绕改下绕和连续拖动十次；逐次检查预览、松手历史、无额外标记。主动加点、编辑、拖动、移段、排序、删除、恢复本段最短；验证备注安全、停留、到达、结束、保存重开、取消、冲突、旧路径和重排。
- 真实应用 375×812 与 1440×900 各记录调整后、选段表单、多点清单、保存重开。确认导航、回放、导出读取确认数据。
- 执行 python3 scripts/agent_guard.py run-tests；特性最终提交核实两项 verify，集成回归，check-submit，全部通过后一次提审。
