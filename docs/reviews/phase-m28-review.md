---
phase: phase-m28
scope: offline
scope_exempt: "static/core/pwa_startup.js、static/core/startup_guard.js 为 PWA 启动与恢复模块"
specs:
  - specs/m28-pwa-startup-reliability
branch: test/integration
reviewed_commit: b65e73f27bf3e345eda4087b3e9c0f126b72b6cd
round: 3
status: APPROVED_TERMINATE
tests_synced: true
reviewer: workbuddy-review
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-20T01:54:52+08:00
supervisor_signoff: APPROVED
review_override: "jing 2026-12-20T01:54:52+08:00 (owner override, no Claude approval; status was FIXED_READY_FOR_REVERIFY)"
---
## 独立代审 · Round 3 · WorkBuddy（受委托接手）

**R5 通过，R1–R5 的技术意见已关闭，本轮未发现新的阻塞项。** 结论仅对应 `b65e73f27bf3e345eda4087b3e9c0f126b72b6cd`。[修复提交](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50516986556)与集成提交 `494f1eb` 的两项 verify 均通过。修复分支随后仅变动评审单。按 AGENTS.md §4.2，此处记录独立技术结论，正式签发仍待 Claude。

- **恢复与撤销**：核对 `pwa_startup.js`、`idb_offline_ui.js`、`data_provider.js` 和 `app.js`。快速恢复、请求回退、手动查看和数据提供层共用当前标签页与本地账号一致性检查；读取完成后复核。独立工作树用临时数据库和虚拟账号实跑 Chrome，`node tests/m28_field.js` 通过：独立未绑定窗口、错配账号均拒绝恢复；跨窗口退出后延迟读取未恢复旧身份，第二账号不显示原清单；联网恢复无需额外 online 事件。
- **离线修改**：`node tests/m17_pwa_browser.js` 通过。新窗口断网时不展示私人数据；已授权原页离线刷新后仍有 3 条待同步，状态栏数量一致，取消退出能保留修改，联网回放及确认退出后的清理通过。
- **既有功能**：`node tests/m28_browser.js` 通过，覆盖 375/393/1440 视口、模拟 A→B→C 版本升级、坏包回退、旧标签页读取、延迟正文、配置 401、超时及身份过期。启动守卫 5 个场景、会话恢复 9 项、PWA 离线 9 项通过；Spec、隐私与差异格式检查通过。与当前主线 `deea372` 合并模拟无冲突。
- **验证范围**：本轮并行运行多组测试，20 次刷新均完成，地图操作 P50/P95/最大为 788/1386/1659 ms；业务接口全挂起时清单与地图 220 ms、操作 632 ms（单次）。与开发方 P95 593 ms 不同，测试负载未统一，不能据此判定性能回归。Python 有 SQLite 连接未关闭的 ResourceWarning，建议后续清理测试资源。未验证手机真机及生产旧包迁移。建议补齐 roadmap 中已完成项。

## 独立代审 · Round 2 · WorkBuddy（受委托接手）

**结论：R1–R4 已通过本轮定向复核；新增 R5 阻塞，修复后请从原单再次提审。** 本轮基线 `598a003ff6331ab48d5f385545cdfd108d89d8d9`，集成快照 `3995a47`。

### R5（P0，阻塞）离线恢复必须统一遵守当前标签页的授权条件

`requirements.md` 的现场弱网补充要求无本地授权时不展示私人数据。独立 Node 模拟使用合成数据：同一标签页已绑定时能在接口超时前恢复本地视图；未绑定时，快速恢复不展示清单，但请求超时或断网后的回退仍向启动调用方返回带用户的离线身份。`static/core/pwa_startup.js:96` 与 `:134`、`static/core/idb_offline_ui.js:147` 两条路径的判断不一致，`static/app.js:5363` 会把该返回值当作可加载用户数据的结果。模拟验证到启动返回值；未实测真实浏览器页面展示或生产账号。

请让所有离线恢复入口共用同一项当前标签页授权与数据归属检查，恢复完成前再次确认授权仍有效。缺失、不一致或已撤销时只保留公共界面和重新验证入口，不载入私人清单、路线或待同步内容，不清除合法快照和队列。请补独立标签页、账号切换、其他窗口退出及延迟响应回归，覆盖断网与在线超时，保留已授权同标签页可用的正例，并同步 testing.md 和新 SHA 双环境 CI。

### 已验证的范围

- R1：已绑定的虚拟用户在弱网下先恢复本地视图，配置与身份 GET 各两次。R2：正文晚于 15 秒出现时补显恢复入口，启动完成后移除。R3：配置 401 异常响应路径显示恢复入口，未误报就绪。
- R4：[待审提交](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50513390306)、[原提交第 3 次](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50510452388/attempts/3)与集成提交均双绿。[主线](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50509847836)同一用例 510.30 ms，路由、图数据、性能用例及 CI 配置无差异，保留 500 ms 阈值，波动单独跟踪。
- 本地队列模拟：验证后两条依序回放；首条 503 时两条保留，重试成功后清空；仅有离线身份时不发送写入。SW 模拟：坏包拒绝安装，A→B→C 后旧版本资源仍返回 A，当前导航返回 C，不可用版本返回 503，API 不入缓存。
- `p0_startup_guard_node.js` 5 场景、`test_p0_session_restore.py` 9 项、`test_pwa_offline.py` 9 项均通过。`check-spec`、`git diff --check` 通过。本机缺少 Playwright，本轮未独立重跑 Chrome 多标签、真机及生产旧包升级；上述定向模拟不替代实机验收。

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

### R5 开发方回复
快速恢复、网络回退、手动查看和数据提供方共用标签页授权校验，异步后复核。真实 Chrome 独立窗口断网与超时、错配绑定、第二账号、跨窗口退出后延迟读取、合法原页恢复和三条队列回放通过。修复与集成双环境通过，CI https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50516986556 。请独立复核。

### 主管 override 合入 · 2026-12-20 01:54（看板按钮）
jing 于 2026-12-20 01:54 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `FIXED_READY_FOR_REVERIFY`（第 3 轮），由 jing 本人审核后合入 `reviewed_commit` b65e73f。上面的状态与终止标记由合并脚本按 jing 的 override 写入，隐私检查照常执行；其他检查的结果只作提醒，见合入输出。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
