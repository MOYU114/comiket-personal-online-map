# 验证计划

临时 SQLite 与模拟 Google API：无授权标记、非个人绑定、个人绑定、重复初始化、同表偏好保留。验证未绑定推拉、无授权绑定、本人新建和选表、会话到期、无 Picker 与 CSV 路径。运行 M6 定向回归、前端语法检查和 `python3 scripts/agent_guard.py run-tests`，提审前执行 `check-submit`。不访问真实表格。

## 2026-12-20 实测

实现 `60b184c028a0c6c0b26829cb08f38fd447d04d71`，基于 `deea372`；提审基线还包含本次测试记录，见 `phase-sheets-personal-only`。

- `python3 -m unittest discover -s tests -p 'test_m6*.py'`：15 项通过。模拟 Google 验证新建、绑定、会话失效与推拉；临时库覆盖本人、无标记、非个人及未知模式，重复初始化、同表偏好保留、空目标零请求。Node 覆盖无选表配置、关闭自动推送及非 Google 用户 CSV 路径。
- `python3 -m unittest discover -s tests -p 'test_planner.py'`：24 项通过。
- `python3 scripts/agent_guard.py run-tests`：带与不带 PyMuPDF 双环境通过，含前端检查。
- 集成 `255a197`：`python3 -m unittest discover -s tests` 共 374 项，通过 373、跳过 1、失败 0；`node --check static/app.js` 通过。架构说明保留两边新增内容。
- `check-branch`、`check-privacy`、`check-spec`、`git diff --check` 均通过。没有访问真实 Google 表格或生产数据库。
