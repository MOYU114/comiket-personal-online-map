# M32 testing

计划：逐页核准 SVG，核对四图统计、编号、边界及旧格；测试注册错误、南馆定位和 M30。运行 python3 scripts/agent_guard.py run-tests，严格执行 40 摊 500ms。

## 2026-12-20 协调回归

实现 `8990f5573e803aad19e86161be9b0589aebbbc2c`：`COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests` 严格双环境全量通过（2/2，without-pymupdf 46 个模块，含 40 摊 <500ms 断言）。回归范围含四图注册、南馆摊格、坐标与导入。上一版 bb1d267 双 CI 失败，不沿用旧版结果。正式四馆路网和离线缓存联调另验。
