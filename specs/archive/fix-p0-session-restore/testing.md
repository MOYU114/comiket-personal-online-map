# 测试

## 新增回归
- `tests/test_p0_session_restore.py`（9 项）：构建号一致与 gzip 模板化；构建号随 static/data 变化、不随 DB 变化；环境变量覆盖净化；SW Network-First、install reload、index 资源全部在预缓存且存在；守护脚本最先加载且 boot 上报；Node 场景；`session_expired` 三种状态；重启后会话仍有效；前端过期提示。
- `tests/p0_startup_guard_node.js`（5 个场景）：在线失败自动修复一次且不碰 IndexedDB；修复后再失败显示面板不循环；离线不清缓存；启动前同源错误触发看门狗、第三方脚本失败忽略；启动成功后不再干预。

## 执行
- `python3 scripts/agent_guard.py run-tests --env current --no-record --jobs 4` → OK（全部模块通过）
- 本机浏览器部署模拟（Chrome headless，Android UA，测试账号，独立 SQLite）：
  - 修复版 A 登录 → 部署修复版 B：第一次打开即运行 B，已登录，3 个展位，守护 `booted=true`。
  - 线上旧版前端登录 → 部署修复版：第一次打开复现「初始化失败：Cannot convert undefined or null to object」（旧前端，预期），第二、三次打开为修复版，已登录、展位正常。
  - 服务器不可达时重新打开：离线缓存正常启动，身份保留。
