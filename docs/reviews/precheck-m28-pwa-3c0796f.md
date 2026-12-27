# M28 PWA 启动可靠性 · 独立预审

**结论：需要修改，暂不建议合入。** WorkBuddy 受用户委托接手审核，2026-12-19。基线 `fix/pwa-startup-reliability` 的 `3c0796f7af92595ea325f8c0b1fe490d89260334`，[两套 verify 均成功](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50504927938)。检查时 `test/integration` 尚无该功能正式评审单；本文仅针对上述提交，不代替开发方提审、签发或变更看板状态。

## R1 · 阻塞：弱网超时后无法使用已有离线清单（验收 3、4）

`static/core/pwa_startup.js:49` 的两次读取预算为 8 秒和 7 秒，最终超时抛出 AbortError。`static/core/idb_offline_ui.js:42`、`:139` 在设备仍报告在线时不把它识别为网络失败。`static/app.js:5332` 要等配置和身份同时成功后才给 ui.user 赋值，`static/core/pwa_startup.js:69` 没有该用户就退出。15 秒面板还可能先于第二次超时出现，此后不会重新生成离线按钮。

- Node VM 定向复现：设备在线、同一虚拟用户的 auth_me/auth_user 一致、配置和快照可用。对两个启动请求注入 AbortError，配置和身份均未回退；ui.user 为空时面板读取快照 0 次、生成离线按钮 0 个。对照注入网络 TypeError，两项均能回退。
- 复审要求：识别启动模块自身超时，区分用户取消；在本地身份一致且未明确失效时可主动查看只读快照及待同步修改，身份到达晚于面板时也可用。补在线卡住的 config、auth/me 两例及 401、身份不一致的反例，保证不会误标已联网登录或重放写入。

## R2 · 阻塞：超过 15 秒仍可能没有可操作的恢复入口（验收 3）

`static/index.html:8` 的两个同步脚本在 head 中运行。`static/core/pwa_startup.js:19`、`:28` 的 3 秒和 15 秒定时器触发时若 body 尚未创建，`static/core/startup_guard.js:72` 会直接返回，未排队补显。`:144` 的 load 兜底还依赖已记录错误，不能覆盖无异常的持续等待。

- Node VM 使用提交中的两个脚本和虚拟时钟：3 秒、15 秒无 body；20 秒提供 body、启动仍未完成，触发 load 后推进至 30 秒，shown 仍为 false，无待执行定时器。手动 showPanel 可正常生成 startupRecovery。
- 复审要求：到期未挂载应在 DOM 可用后补显，成功启动则取消；补延迟正文、核心脚本阻塞和恢复后不重复弹窗测试。

## R3 · 错误处理：未处理的 401 被标记为启动完成（验收 4）

`static/app.js:5333` 配置请求指定 skipAuthRedirect，`:169` 抛出带 status 的错误，`:5371` 对所有 401 直接 markBooted。模拟配置返回 401 时仍为 verifying，没有登录或恢复入口。当前 `backend/server.py:620` 的配置接口公开，属于异常响应注入结果，不是对生产故障根因的认定。请仅在已处理的登录界面可操作时结束守卫，其余错误显示恢复入口，并保留正常 auth/me 过期用例。

## 复审证据

`node tests/p0_startup_guard_node.js` 5 场景通过。上面的 VM 验证为定向模拟，本轮没有重跑真实浏览器或全量测试。`tests/m28_browser.js:24` 删除版本参数，A/B/C 都使用同一套新版实现；`:110` 只校验卡住后出现面板与重载，未断言可进入离线清单。请增加不剥离版本参数的旧版多标签升级、IDB open 阻塞、有效快照弱网启动回归，更新 `specs/m28-pwa-startup-reliability/testing.md`，随正式评审单提供最终 SHA 和双环境 CI。
