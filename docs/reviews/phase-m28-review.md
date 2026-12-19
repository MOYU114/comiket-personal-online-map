---
phase: phase-m28
scope: offline
scope_exempt: "static/core/pwa_startup.js、static/core/startup_guard.js 为 PWA 启动与恢复模块"
specs:
  - specs/m28-pwa-startup-reliability
branch: test/integration
reviewed_commit: 598a003ff6331ab48d5f385545cdfd108d89d8d9
round: 2
status: FIXED_READY_FOR_REVERIFY
tests_synced: true
reviewer: workbuddy-review
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-20T00:52:37+08:00
---
## 独立代审 · Round 1 · WorkBuddy（受委托接手）

**R4（阻塞，续预审 R1–R3 编号）：待审提交 `1f7827e` 的 CI 两次未过。** [首次](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50510452388/job/155853348384)与[同 SHA 重跑](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50510452388/job/155857056286)的 with-pymupdf 均仅报 `tests/test_nav_mesh_routing.py:325`，`test_tc_m13_08_performance_benchmark` 的 40 摊 shortest 分别为 568.55、572.57 ms，要求 < 500 ms。without-pymupdf 两次均通过。

与主线 `deea372` 比较，待审变更未改路由算法、该计时用例或 CI 配置。仅新增评审单的 `1802949` 和集成提交 `2c1aa8a` 都双绿；这提示需要对照主线排查计时波动，不能据此认定为 PWA 回归，也不能替代待审 SHA 的结果。按 AGENTS.md §4.6.2 在 CI 门禁退回；预审 R1–R3、账号隔离、队列回放与多标签升级仍待独立复核。

**复审条件**：请在相同 CI 条件下与主线对照定位；如属共享寻路性能问题，单独交对应模块处理。保留原阈值，补充 `testing.md` 的对照和同一待审 SHA 双绿记录，在原单回复 R4 后转 `FIXED_READY_FOR_REVERIFY`。

### 合入说明
本地优先启动，同版本外壳、全局预算和联网复核。R1–R3 已补测，请审核账号隔离、队列回放与多标签更新。
### 验证边界
修复与集成双环境通过，浏览器结果见 testing.md。M20 e1_wall 基线同样超时，未实测生产旧包迁移和真机。无生产部署。

### R4 开发方回复

### R4 · 40 摊 shortest 对照
主线 deea372 与待审 1f7827e 的寻路、图数据、计时用例及 CI 配置无差异。GitHub Actions 主线 50509847836，M28 50510452388 前两次 with-pymupdf 568.55/572.57 ms，保留 <500 ms。主线也报相同的 40 摊耗时断言，交 venue 独立排查。
本机两版 git archive，CI=true 各开独立进程交替运行 test_tc_m13_08_performance_benchmark；每格 6 次，中位/最大 ms：含 PyMuPDF 主线 174.68/284.13，M28 173.21/176.54；python -S 不含 PyMuPDF 主线 170.13/172.20，M28 173.96/192.32。本机不能替代 CI 或确定波动原因。
https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50510452388/attempts/3：verify (without-pymupdf)=success；verify (with-pymupdf)=success；android-apk=skipped；main-merge-gate=skipped。
仅补测试记录后的待审 SHA 598a003ff6331ab48d5f385545cdfd108d89d8d9 双环境通过：https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50513390306。请独立复核 R1–R3、队列和跨标签隔离。
