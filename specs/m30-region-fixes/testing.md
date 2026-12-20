# M30 区域标记修复验收

2026-12-20，代码 ef50889c4de41d943a238a2c41fca0b1cb912aa7（main 7df6592）。

- `node tests/test_m30_regions.js` 通过：并发、迟到确认、冷启动、旧队列、账号与届次隔离。
- `python3 -m unittest discover -s tests -p 'test_m3[05]*.py'`：4/4 通过，有 SQLite ResourceWarning。
- `python3 tests/m30_preview.py <临时目录>` 19.18 s：真实 IndexedDB 双标签页、延迟回包、两次关闭网格冷启动；1440 和 375 宽互斥、撤销、12→28→27 格、5 站、离线再联网和删除通过。
- `NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m31_browser.js` 40.38 s 通过，11/20 秒单响应及失败恢复正常。
- `test_tc_m13_08_performance_benchmark` 用 sys.setprofile 采集返回帧 short_ms，511.09 ms（含采集开销），超过 500 ms；本机仅作记录，严格阈值以 CI 为准。
- 提审前在特性和隔离集成执行 `python3 scripts/agent_guard.py run-tests`，检查隐私、目标 SHA 两环境 CI 和 check-submit；最终 SHA 与结果见独立评审单。
