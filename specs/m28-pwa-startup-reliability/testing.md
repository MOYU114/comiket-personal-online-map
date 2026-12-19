# M28 测试记录

## 计划
- Python unittest：静态资源版本、SW 策略、身份状态、IDB 隔离。
- Node：启动阶段状态机、超时与一次性读取重试、遥测脱敏。
- 浏览器（若环境提供 Playwright）：真实 SW、持久化上下文、虚拟账号、连续 A→B→C 升级、多标签、弱网/断网/恢复、IDB 阻塞和 375/393/1440 视口。

## 结果
待实现完成后填写命令、提交 SHA、样本数、失败阶段和恢复耗时。原始生产故障当前未稳定复现，不能作为已证实根因。

### 2026-12-19 本机 Chrome / f799a99 基线上的修复工作树
NODE_PATH 指向 playwright-core，node tests/m28_browser.js；同一持久配置、真实 SW、虚拟账号。A/B/C 及坏包、重连共 9 次 DOM 就绪 311–1014ms，四次解除阻塞后重新导航 583/739/429/360ms。四类 GET 各两次；401 后离线身份不可用，保留快照两条及待同步一条。node tests/m17_pwa_browser.js、node tests/m22_browser.js 通过；node tests/m20_browser.js:256 等待 e1_wall 在基线与修复版均超时。原始生产故障未复现，未获得同条件修复前性能基线。
