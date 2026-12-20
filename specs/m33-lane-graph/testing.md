# M33 测试记录

## 历史迭代

2a8e0e1bc1：COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境通过（各47模块）。a4aa326 首次严格运行 583.77ms，改用距离下界剪枝与投影筛选后 40 摊 <500ms 原断言通过。python3 scripts/build_nav_graph.py --cells <(git show bb1d267:data/booth_cells_C109.json) --verify 通过，5601 格，四图单连通、障碍检查通过。R3 跨馆横道 y=51.5/80.9；更新离线基准和旧路径断言。venue 范围补充 data/nav_obstacles_C109.json 为中庭及南馆几何。依赖 M32 正式摊格和注册，南馆比例估算；未做官图逐墙叠图验收。
c9ffa44：python3 -m unittest discover -s tests -p 'test_m33*.py' 通过 1 项（17 组 Python/Node 对照，0.050s）。python3 scripts/agent_guard.py run-tests 未通过：with-pymupdf 的 test_m20_route_editor.py 报 FAILED，随后创建临时目录时报 Broker record capacity exhausted (8192/8192)，失败原因待隔离复查。M32 已有数据变更，尚未复验正式图、R3 和性能，不可提审。

## 测试计划
双端合成图覆盖缺图、版本过期、非法边、隔离、投影和障碍。正式数据核验四馆连通、R3 禁行、40 摊 500ms。执行 python3 scripts/agent_guard.py run-tests 并记录结果。

## M33 + M38 联合验证 · 2026-12-20

实现提交 `62f3a204a26881c0114bc11b15bffcc4abec3b48`，主线 `64f2e28`。M32 四馆正式格库已在本分支，不再使用外部输入。以下命令在 Python 3.12 和 Node 22 运行，独立图像叠加检查另用装有 PyMuPDF 与 Pillow 的解释器。

- `python3 scripts/build_nav_graph.py --verify --out /tmp/nav_graph_check.json` 后用 `cmp` 比对仓库路网，逐字节相同。图版本 `8d1633aa3322be66`，四图各一个连通分量。共 500 节点、858 条双向边，未丢弃分量，边和 5601 个整格的接入线均未穿过建模障碍。
- `python3 scripts/verify_nav_graph.py --out-dir /tmp/nav_verify` 生成四张 C109 叠图，对照官方原图及 Big Sight 1F 图检查东馆隔墙、东 7 斜边、西馆中庭四角和南馆岛排。中庭上部不贯通，横道 y=51.5/80.9，纵道 x=39.1/61.6，内部无中纵线。南馆走行距离仍按格宽和页面比例估算。
- 补充逐格检查，向运行时挂接函数传入 a、b 半格中心、摊格矩形、朝向和既有通道位置。11202 个半格全部接入，碰撞为 0。

| 分图 | 整格 | 节点 | 双向边 | 半格最长接入距离（米） |
| --- | ---: | ---: | ---: | ---: |
| e123 | 2187 | 190 | 331 | 5.60 |
| e7 | 1014 | 84 | 143 | 3.95 |
| w12 | 1500 | 146 | 248 | 5.07 |
| s12 | 900 | 80 | 136 | 3.45 |

- `python -m unittest tests.test_m38_router_perf tests.test_m33_lane_graph tests.test_nav_mesh_routing tests.test_m26_lane_snap_fix tests.test_m21_storage.TestBoothStorage.test_m32_south_route_api` 通过 19 项。覆盖四馆 300 对路径、5276 个岛中与岛角摊随机吸附、R3 四段、版本与坏图隔离、拒绝跨图直线和断路回退。南馆 API 分别用真实图与显式缺图验证纯南馆、东南混合清单，四次返回 200，缺图清单保留，真图返回非空折线。
- `node tests/test_m32_startup.js data/nav_graph_C109.json` 通过。另测 `python -m unittest tests.test_hall_routing tests.test_m20_nav tests.test_m29_waypoints tests.test_m35_day_itinerary` 通过 36 项。
- `uv run --no-project --offline --python 3.12 --with pymupdf python scripts/agent_guard.py run-tests --jobs 2` 在实现提交上运行。without-pymupdf 49/49 模块通过，with-pymupdf 48/49，唯一异常是 test_agent_guard.py 创建临时目录时磁盘已满（Errno 28）。该模块独立运行 31/31 通过。36 个 JS 文件语法检查和 3 项独立 Node 脚本通过。双环境最终结论及精确提审提交见联合评审单。
