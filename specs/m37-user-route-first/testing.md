# 验证计划

主动重排：Python 与 JS 各测真实 42 摊全日和非连续 14 摊，heat ≤300ms、smart ≤5s（路由提速后 ≤2s）、strict / shortest ≤2s。固定构造可改善的乱序输入，验证策略结果、完整排列、保护槽、已买/锁链及端点，确认刷新一致；有序输入不强求变动。浏览器实际点击全选、非连续选择及顺路插入，验证 3 秒提示、取消、迟到、超时、计数及真实失败。
临时 SQLite 与 Node：默认优化计数零，幂等、跨连接与换号，增删已买、票种权重、端点、手绘和插入顺序。
真实 42 摊读和新增各 ≤300ms，插入 ≤200ms；COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境，40 摊 shortest <500ms。

## M35 联测与兼容回归
基线 84f75c7（主线 9a0ff81）。`python3 -m unittest tests.test_m37_route tests.test_m35_day_itinerary tests.test_m29_waypoints tests.test_m20_route_editor.RouteEditorTests.test_t1_t2_t17_t19_offline_editor_and_router_equivalence tests.test_venue_followups.OfflineDayStarts`。42 摊读取/新增/插入 31.82/43.76/107.01 ms，零优化；旧门迁移与离线编辑已复测通过。新增回馆导出用例首次 ID 预期漏账号前缀，已修正。双环境以特性分支 CI 为准；严格本机全量由协调员排队。

## 实测
7f340eb466a10eee5a20e74c0c917da550efc15d：临时 SQLite + Node，42 个真实格位读 36.49、新增重读 29.04、插入 87.86 ms；M34 五项通过。严格双环境 run-tests 未通过：并发下插入 289.44 ms、40 摊 shortest 854 ms；另见 hall_api、M11、M20、M21 离线与存储、M23、M29、M3、planner、venue_followups（首次落库、旧门计时、导出与离线兼容等）。定位插入逐候选重复寻旧边，改为复用当前 leg_meters；初始化版本改零。未宣称全量通过。真实跨设备、M35 联测与跨图插入未验。
