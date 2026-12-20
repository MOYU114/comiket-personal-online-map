# 验证计划
临时 SQLite 与 Node：默认优化计数零，幂等、跨连接与换号，增删已买、票种权重、端点、手绘和插入顺序。
真实 42 摊读和新增各 ≤300ms，插入 ≤200ms；COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 双环境，40 摊 shortest <500ms。

## 实测
7f340eb466a10eee5a20e74c0c917da550efc15d：临时 SQLite + Node，42 个真实格位读 36.49、新增重读 29.04、插入 87.86 ms；M34 五项通过。严格双环境 run-tests 未通过：并发下插入 289.44 ms、40 摊 shortest 854 ms；另见 hall_api、M11、M20、M21 离线与存储、M23、M29、M3、planner、venue_followups（首次落库、旧门计时、导出与离线兼容等）。定位插入逐候选重复寻旧边，改为复用当前 leg_meters；初始化版本改零。未宣称全量通过。真实跨设备、M35 联测与跨图插入未验。
