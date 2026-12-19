# 验证计划

临时 SQLite 与模拟 Google API：无授权标记、非个人绑定、个人绑定、重复初始化、同表偏好保留。验证未绑定推拉、无授权绑定、本人新建和选表、会话到期、无 Picker 与 CSV 路径。运行 M6 定向回归、前端语法检查和 `python3 scripts/agent_guard.py run-tests`，提审前执行 `check-submit`。不访问真实表格。
