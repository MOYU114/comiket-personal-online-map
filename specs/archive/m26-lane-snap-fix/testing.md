# M26 回归 · 93d84f8b6309c2df5be163e23dd44e9c2fae763b

基于 origin/main f799a99。执行 `python3 scripts/agent_guard.py run-tests --env both --no-record` 两套通过，最终文档提交再跑 `run-tests` 记账。精确比较，未放宽距离容差。

| 场景 | 原始 → 加泳道 → 对齐岛摊终点 |
|---|---|
| 東7 W-48a / API、离线 Markdown | 20 → 16 → 13 m；跨馆总段 300 → 296 → 293 m，换馆仍 280 m |
| 60 分钟自选起点 / 25、63 分钟到门 | 步行 0.7 → 0.6 → 0.5 分钟；ETA 60.5、25.5、63.5 |
| 東7 自动出口 | out-near 18 → out-far 16 → out-far 13 m；手选 out-near 15 m |
| 西1 自动、手选 | 91 → 91 → 90 m，138 → 138 → 137 m；自动 1.7 → 1.6 分钟 |
| 西2 い-52b | 87 → 83 → 82 m |
| Android golden 六场景 | 1668、1379、1277、1457、1698、0 m 前后相同；折点与接入坐标重导 |

新增过道消除绕行；终点落在可走边，不再计向摊位面伸出的短线。`python3 scripts/export_golden_vectors.py` 采用与 JS 同一 legacy 入口 fixture 去掉 hall_entrances，仍读真实 C109 路网；24 坐标、6 场景 deep equal。`test_m20_phase3` 按横道两侧实际格子判断双侧标注，保留每馆每区块至少一次。

`python3 scripts/build_nav_graph.py --verify --sync-aisles`：东123、东7、西12 各 1282、535、887 边，单连通且无碰撞。`python3 -m unittest tests.test_m26_lane_snap_fix` 2/2，4430 格逐格检查 a/b/ab 正面边并固定种子随机投影（误差 ≤0.0051 地图单位）。`node tests/m26_browser.js` 在本机 Chrome 375/1440 均通过，第 13→14 站同道拖动，途经点 (36.95,52.1004)，終点 ハ-08a (36.95,53.34)。六张截图随评审单提交。

## R1 · 40 摊性能
退回基线 ee4bb8a932d39d0a2a9c7bbc871af78e64e83c89。Actions 50504612812 第 7 步首个失败均为 test_tc_m13_08_performance_benchmark：with-pymupdf 1105.95 ms (155835268367)，without-pymupdf 1124.76 ms (155835268609)，要求 shortest < 500 ms。同步主线 ab90c980d492a2bf4dff92178e3df3184239dc26 后代码提交 820f4a210e8f5612015a975cb3884d522e9b4bd9。
`COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests --jobs 2`：with-pymupdf 和 without-pymupdf 全部通过。单次规划按有向端点、精确时刻和 known 复用转移；已在边上的点先查边界框，保留舍入平局、遮挡和非命中回退。新增投影平局、非平局和碰撞回归；保留 15/500 ms 原门限。最终待审 SHA 及两项远程作业以原评审单 R1 回复为准。
