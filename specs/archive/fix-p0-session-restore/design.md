# 设计

1. **构建号**（`backend/server.py`）：`compute_build_id()` 对 `static/**` 与 `data/*.json|*.svg` 做 SHA-256，取前 12 位；`CMK_BUILD_ID` 可覆盖。`_send_static_file` 对根目录的 `sw.js`、`index.html` 替换 `__CMK_BUILD__`（gzip 分支即时压缩，不进 mtime 缓存）。
2. **Service Worker**（`static/sw.js`）：`CACHE_VERSION` 含 `BUILD_ID`；install 用 `cache: "reload"` 预缓存；导航与应用壳 Network-First（4s 超时回退缓存，迟到的网络响应仍回填）；地图/数据仍 Cache-First（随构建号整体换新）；补齐预缓存清单（`route_editor.css`、`manual_route_editor.js`、`route_editor_map.js`、`route_editor_list.js`、`startup_guard.js`）。`/api/*` 依旧 Network-Only。
3. **启动守护**（`static/core/startup_guard.js`，head 内最先加载）：记录启动前同源脚本错误/加载失败；`boot()` 成功调用 `markBooted()`，失败调用 `fail(err)`；load 后 8s 仍未启动且有错误也触发恢复。恢复：在线且本标签页本构建未修过 → 注销 SW、删除 `cmk-static-v*` 缓存、重新加载；否则显示恢复面板。不触碰 IndexedDB。
4. **身份**：`/api/auth/me` 增加 `session_expired`；前端在服务器明确未登录时才清空内存态并打开登录层（过期时带提示）；身份请求异常走 `boot().catch` → 守护面板，不清空。

## 风险
- Network-First 在弱网下首屏最多多等 4s 才回退缓存。
- 已装旧 SW 的手机在本次部署后仍可能有一次异常打开（旧 SW 无法远程修复），下一次打开即更新。
