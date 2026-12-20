# 验证计划

使用临时数据库、示例清单和本机 Chrome。1440px 覆盖三个分隔条拖动、宽高限制、刷新、双击、键盘、视口不变、工具栏、单容器表头与列对齐。1140px 检查断点，375px 检查单栏和抽屉。验证离线资源、运行 agent_guard 的 check-privacy、check-spec、run-tests 和 check-submit，远端核实两套 CI。

## 本轮记录

- 基线：64f2e28，分支：feat/m40-panel-resizer。
- node 静态脚本语法检查通过，check-spec specs/m40-panel-resizer 通过，check-privacy 通过。
- python3 scripts/agent_guard.py run-tests --env without-pymupdf --no-record 在允许回环端口后通过除 test_nav_mesh_routing.py::test_m32_south_parity 外的全部模块。该测试在本机 Python 3.9 使用 zip(strict=True)，属于既有运行环境兼容问题，与 M40 文件无关。
- M40 浏览器回归脚本为 tests/m40_panel_resizer_browser.js。命令 NODE_PATH="$HOME/.cache/comiket-playwright/node_modules" node tests/m40_panel_resizer_browser.js 在本机 Chrome 实跑约 3.5 秒，输出 PASS M40 real pointer drags, persistence, reset, layout, editor and mobile hide。断言覆盖 1440px 三个真实鼠标拖拽、刷新持久化、双击复位、viewBox 保持、地图拖拽与文字选区隔离、工具栏按钮高度、表头与数据列对齐、编辑弹窗和 375px 分隔条隐藏。
- GitHub Actions run 50593280505 已通过 `verify (without-pymupdf)` 和 `verify (with-pymupdf)`，提交 b1fd56d。android-apk 与 main-merge-gate 按工作流条件跳过。
