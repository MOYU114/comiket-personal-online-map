# M28 设计

## 1. 版本与 SW
后端继续以静态/data 内容哈希替换 `__CMK_BUILD__`。SW 使用内容哈希命名 cache；安装并发拉取，含响应体和缓存写入总预算 15 秒，校验 X-Cmk-Build，HTML 引用带版本参数，核心 shell（index、startup_guard、app、provider、IDB、样式）不完整则安装失败且不 `skipWaiting`。激活保留当前和上一代，有窗口时延后回收旧代，旧页按版本参数读取，避免旧标签页因立即删缓存失效。导航和静态资源优先完整同代缓存，未命中仅允许同版本有界网络补读，不能无限等待。

## 2. 启动状态机
`startup_guard.js` 在首个脚本加载前创建阶段提示和恢复面板，阶段为 `navigation`、`core`、`config`、`identity`、`booths`、`route`、`interactive`。3 秒显示当前阶段，8 秒仅对幂等读取重试一次，15 秒显示“重新连接/使用离线版本”。失败不清空用户状态；只有服务端明确 `authenticated:false` 才转未登录，`session_expired` 转过期。

## 3. API 读取
新增 `pwa_startup.js` 提供 `withTimeout`、`retryRead`、`mark`、`fail`。`app.js` 的 API helper 对 白名单 GET 采用 8 秒超时并最多一次重试，POST/PATCH/DELETE 不重试。错误分类为 network、timeout、http、auth，不记录响应体。

## 4. 数据安全
IDB 继续按 userId 隔离。网络失败只读快照和待同步队列，不删除数据；明确登出才清理对应用户。IDB open blocked/upgrade 超时转为可见错误，不能阻塞整个首屏。

## 5. 可观测性
`performance` mark/measure 和内存 ring buffer 保存最多 32 条事件，事件字段为 `stage`, `status`, `durationMs`, `errorKind`, `build`; 通过 `CustomEvent('comiket:pwa-startup')` 供 DevOps 接入，不发送网络、不含 PII。

## 现场弱网补充（优先于原设计）
保留同代 SW 外壳；公开配置与会话绑定的 IDB 快照并行恢复，后台验证和拉取。按 navigationStart 共用 3/8/15 秒预算。离线标志不授予写权限，显式失效、登出或切换撤销本地展示，重连先核验，待同步或用户操作时不覆写视图。

### R5
快速恢复、身份回退、手动离线清单共用标签页绑定和 IDB 双身份检查，跨窗口撤权更新代次，异步返回后复核。拒绝展示不清除快照或队列。
