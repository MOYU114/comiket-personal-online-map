# M32 testing

R1 计划：双端同日南2b1、b20，混排東7，跨日、补图恢复及 API 严格 JSON；仅专项本机，精确提交双 CI，全量由 Coordinator 串行。

计划：逐页核准 SVG，核对四图统计、编号、边界及旧格；测试注册错误、南馆定位和 M30。运行 python3 scripts/agent_guard.py run-tests，严格执行 40 摊 500ms。

## R1 专项实测

实现 `c04fba7490986fd5e608a3189b6c477e0887acad`（主线 9a0ff81）。修复前同日南2b1、南2b20 触发 Python KeyError: scale_x，JS travelCost 的 meters/mins 均 NaN。修复后 `python3 -m unittest discover -s tests -k test_m32_south` 2/2 通过：双端纯南、混排東7、跨日、零比例尺、模拟补图共五组；GET /api/route 两次 200、严格 JSON、清单保留。CI 以最终推送提交为准，真实 M33 图由集成复验。

## 2026-12-20 协调回归

实现 `8990f5573e803aad19e86161be9b0589aebbbc2c`：`COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests` 严格双环境全量通过（2/2，without-pymupdf 46 个模块，含 40 摊 <500ms 断言）。回归范围含四图注册、南馆摊格、坐标与导入。上一版 bb1d267 双 CI 失败，不沿用旧版结果。正式四馆路网和离线缓存联调另验。
