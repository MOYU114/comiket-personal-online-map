# M28 测试记录

## 计划
- Python unittest：静态资源版本、SW 策略、身份状态、IDB 隔离。
- Node：启动阶段状态机、超时与一次性读取重试、遥测脱敏。
- 浏览器（若环境提供 Playwright）：真实 SW、持久化上下文、虚拟账号、连续 A→B→C 升级、多标签、弱网/断网/恢复、IDB 阻塞和 375/393/1440 视口。

## 结果
待实现完成后填写命令、提交 SHA、样本数、失败阶段和恢复耗时。原始生产故障当前未稳定复现，不能作为已证实根因。

### 2026-12-19 本机 Chrome / f799a99 基线上的修复工作树
NODE_PATH 指向 playwright-core，node tests/m28_browser.js；同一持久配置、真实 SW、虚拟账号。A/B/C 及坏包、重连共 9 次 DOM 就绪 311–1014ms，四次解除阻塞后重新导航 583/739/429/360ms。四类 GET 各两次；401 后离线身份不可用，保留快照两条及待同步一条。node tests/m17_pwa_browser.js、node tests/m22_browser.js 通过；node tests/m20_browser.js:256 等待 e1_wall 在基线与修复版均超时。原始生产故障未复现，未获得同条件修复前性能基线。

### 预审 R1–R3 · 2026-12-20
真实 Chrome 持久上下文：在线标志为真、身份 GET 两次超时后仅可读取同账号快照与待同步内容；正文延后超过 15 秒且解析未结束须补显唯一恢复面板；配置 401 要有恢复入口且不可标记 ready。明确身份失效后断网不得还原身份。

3c0796f 后预审修复：node tests/m28_browser.js 与 node tests/m17_pwa_browser.js 通过，Chrome 真实 SW，四类阻塞 GET 各两次；身份超时后可见清单；正文 16 秒后仍 loading 时补显；配置 401 不报 interactive。python3 -m unittest discover -s tests -p test_p0_session_restore.py 9 项通过。

## 现场弱网补充（优先于原设计）
使用 tests/m28_field.js 比较 e38896a 与本轮代码，真实 SW + 持久化 Chrome，本地虚拟用户。连续 20 次普通 reload，汇总最近秩 P50/P95/max；业务接口全挂起时检查实际缩放拖动、清单、起点、重连。

2026-12-20：node tests/m28_field.js（20 次刷新、全业务接口挂起、无 online 事件恢复验证及跨窗口退出）、node tests/m28_browser.js、node tests/m17_pwa_browser.js、test_p0_session_restore.py 通过。基线 e38896a 的配置/清单和地图/手势 P50、P95、max 分别 157/232/265、269/316/386、452/669/697 ms；全挂起手势 15444ms（n=1）。保留操作中的本地视图，身份恢复不代表动线已同步。

### 最终验收（SHA 见 phase-m28 reviewed_commit）
Chrome：node tests/m17_pwa_browser.js、node tests/m28_browser.js、node tests/m28_field.js 通过；含队列、R1–3、缓存和 IDB 阻塞、跨窗口退出。20 次配置/清单地图/手势 P50、P95、最大 194/266/418、212/275/435、381/537/593 ms；全接口挂起 117/122/278 ms、缓存挂起 2352/2397/2546 ms（各一次）。双环境 python3 scripts/agent_guard.py run-tests 按提交记账。旧生产包及真机未验证。

### R4 · 40 摊 shortest 对照
主线 deea372 与待审 1f7827e 的寻路、图数据、计时用例及 CI 配置无差异。GitHub Actions 主线 50509847836，M28 50510452388 前两次 with-pymupdf 568.55/572.57 ms，保留 <500 ms。主线也报相同的 40 摊耗时断言，交 venue 独立排查。
本机两版 git archive，CI=true 各开独立进程交替运行 test_tc_m13_08_performance_benchmark；每格 6 次，中位/最大 ms：含 PyMuPDF 主线 174.68/284.13，M28 173.21/176.54；python -S 不含 PyMuPDF 主线 170.13/172.20，M28 173.96/192.32。本机不能替代 CI 或确定波动原因。
https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50510452388/attempts/3：verify (without-pymupdf)=success；verify (with-pymupdf)=success；android-apk=skipped；main-merge-gate=skipped。

### R5
R5：同一 Chrome profile 测试独立未绑定窗口、合法刷新、账号不匹配、退出广播、迟到响应与队列不变。

598a003 后 R5：node tests/m28_field.js、node tests/m28_browser.js、node tests/m17_pwa_browser.js、test_pwa_offline.py 通过。真实 Chrome 独立窗口断网和在线超时、错配绑定均拒绝，跨窗口退出后释放延迟 IDB 响应仍拒绝；第二账号注册后旧标签页不能借用新身份。M17 新窗口拒绝、合法原页刷新保留 3 条待同步并回放。最终 SHA 和 CI 见原单。
