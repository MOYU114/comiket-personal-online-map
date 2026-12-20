# 验证计划

主动重排：Python 与 JS 各测真实 42 摊全日和非连续 14 摊，heat ≤300ms、smart ≤5s（路由提速后 ≤2s）、strict / shortest ≤2s。固定构造可改善的乱序输入，验证策略结果、完整排列、保护槽、已买/锁链及端点，确认刷新一致；有序输入不强求变动。浏览器实际点击全选、非连续选择及顺路插入，验证 3 秒提示、取消、迟到、超时、计数及真实失败。
临时 SQLite 与 Node：默认优化计数零，幂等、跨连接与换号，增删已买、票种权重、端点、手绘和插入顺序。
真实 42 摊读和新增各 ≤300ms，插入 ≤200ms；COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境，40 摊 shortest <500ms。

## 主动重排实测（2026-12-20）

- 基线 ff00609：同馆 42 个真实格位中每隔两站选一站，旧 strict/shortest/smart 都报没有相邻选中站、换位 0，heat 被拒。旧全选 smart 本机样例约 2.15s，重评 21107 次；没有据此推断线上最长耗时。
- D 0d7d9d7、E 集成 34ee32f、修正 995ba73。新选区按原槽回填，不允许跨未选槽拆开锁链。旧 T4 改验选中集合去重、全局优先级、未选站位置和内部路径。32 项严格专项通过。首次全量在 test_m37_strategies、test_venue_followups 失败；修正空清单离线兼容和 heat 测试传参与产品一致，保留所有耗时门槛。
- `COMIKET_PERF_STRICT=1 python3 -m unittest tests.test_venue_followups.OfflineDayStarts tests.test_m37_strategies tests.test_m37_confirm_order` 6 项通过，后者包含 8 组 Python/JS 预览、关闭重开 SQLite 与换号隔离。全日 42 站 heat/smart/strict/shortest（Python/JS，毫秒）：111/142、1724/577、170/231、97/232；非连续 14 站：81/145、98/183、102/199、99/193。计时从编辑预览调用至获得结果，不含用户点击与保存时间。不同批次有波动，首轮临时组合曾见 JS heat 394ms、Python smart 5567ms，独立热点候选不计入正式成绩。
- `NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m37_preview_browser.js` Chrome 375/1440 真实本地 HTTP：主按钮、全日和 14 站跨槽、插入、撤销、3s 提示、取消与晚到、15s 超时、错误、零变动、确认并刷新均通过。`python3 scripts/agent_guard.py run-tests --jobs 2` 995ba73 两环境各 51 模块与 Node 通过（115s、85s）；远端 50586124570 两环境通过。M39 合入及去 M34 历史后须复核，尚未提审。

- 同步 PR #13 后基线 e53478f：`node tests/test_m30_regions.js`、`node tests/m37_preview_browser.js`、`python3 tests/m30_preview.py <临时截图目录>` 通过，375/1440 下实点重新规划与顺路插入，区域离线编辑、重连、双标签及关闭网格冷启动通过。M30 脚本须由 Python 入口提供示例库和登录上下文。没有修改 M31 启动预算或 M32 注册表。

## M35 联测与兼容回归
基线 84f75c7（主线 9a0ff81）。`python3 -m unittest tests.test_m37_route tests.test_m35_day_itinerary tests.test_m29_waypoints tests.test_m20_route_editor.RouteEditorTests.test_t1_t2_t17_t19_offline_editor_and_router_equivalence tests.test_venue_followups.OfflineDayStarts`。42 摊读取/新增/插入 31.82/43.76/107.01 ms，零优化；旧门迁移与离线编辑已复测通过。新增回馆导出用例首次 ID 预期漏账号前缀，已修正。双环境以特性分支 CI 为准；严格本机全量由协调员排队。

## 实测
7f340eb466a10eee5a20e74c0c917da550efc15d：临时 SQLite + Node，42 个真实格位读 36.49、新增重读 29.04、插入 87.86 ms；M34 五项通过。严格双环境 run-tests 未通过：并发下插入 289.44 ms、40 摊 shortest 854 ms；另见 hall_api、M11、M20、M21 离线与存储、M23、M29、M3、planner、venue_followups（首次落库、旧门计时、导出与离线兼容等）。定位插入逐候选重复寻旧边，改为复用当前 leg_meters；初始化版本改零。未宣称全量通过。真实跨设备、M35 联测与跨图插入未验。
