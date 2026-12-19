---
phase: phase-m31
specs:
  - specs/m31-field-startup
branch: test/integration
reviewed_commit: 895ea7dad58c8f5fb87b3e8f5a9edbb7602e4f8c
round: 1
scope: offline
scope_exempt: "static/core/pwa_startup.js 负责 PWA 首绘、离线路网就绪检查与恢复超时，需协调动线恢复；static/app.js 仅接线（+9/-14），不修改路由算法、路网或编辑器。"
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T04:16:09+08:00
---

# M31 现场启动

清单首绘不再等待后台动线。路网校验与恢复分别设置 5 秒和 10 秒超时，失败允许原页重试。请重点审查切换用户、日期、刷新代次及注销后的旧回调隔离。基于 f7396a5f401b5c77f07073d84353040c95ea21c7，无其他待审功能依赖。

## 实测与限制

详见 specs/m31-field-startup/testing.md。开发者在 8eb0bf53afb2ce934a475b1b7a651eb43a53a6f0 对应版本完成 M28、M31 浏览器整组验证：关键启动项挂起仍阻塞；后台 route 挂起时清单可用，超时局部重试恢复；坏图、缺图不规划，检查跨账号成功与失败回调丢弃。旧 M28 第 145 行等待已清除的启动阶段曾超时，已按关键项与后台项分别验证。未附真机或双尺寸截图。

本地非严格两环境各 46 模块通过。独立严格 40 摊基准曾用时 569.53、668.52 ms，均超过 <500 ms 要求。并发结束后独占窗口串行单次执行 `COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests`，原提交 with/without PyMuPDF 各 46 模块通过（24/21 秒）；无法以 ps 独立核查进程，未取得通过时的单项耗时，不推断超限原因或宣称波动消失。未改阈值。原提交 CI 50534098940 与仅补测试记录后的评审基线 CI 50534506054 均双环境通过。
