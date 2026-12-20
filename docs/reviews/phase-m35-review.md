---
phase: phase-m35
specs:
  - specs/m35-day-itinerary
branch: test/integration
reviewed_commit: 571e4737972075b358bae161896999e30ac55609
round: 1
scope: editor
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
spec_partial: false
docs_exempt: "仅扩展架构文档已列出的 route_groups 双端模块并接线，未新增模块、服务接口或部署依赖。"
release_revision: ""
release_url: ""
updated_at: 2026-12-20T04:24:00+08:00
---

# M35 当日多馆行程

以 f7396a5f401b5c77f07073d84353040c95ea21c7 为基线，无待审功能依赖。按当日站序合并连续同图段，保留回馆与纯端点段；有向转场只累加已知耗时。旧路线可从 steps 独立生成摘要，不修改寻路和草稿。请核对端点去重、跨天隔离、回馆和未知耗时提示。

严格串行 COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 两环境各 47 模块通过（25/22 秒），CI 50535286718 两环境通过。历史 40 摊超限 1110.17、788.14、918.70ms 详见 specs/m35-day-itinerary/testing.md，保留 <500ms。Node 旧路线 w12→e7→w12 验证返回提示和切日隐藏；未实机核验，未附双尺寸截图。
