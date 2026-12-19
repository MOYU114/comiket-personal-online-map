# P0：部署后手机端空白主界面（身份/地图/展位全空）

## 背景
2026-12-19 当天多次合入并部署后，jing 的 Android 手机 PWA 打开后「更多工具」没有身份块、地图空白、展位为 0、当天起点为空，看起来像登录态丢失。

## 结论（根因）
不是会话丢失。线上日志显示手机当时 `/api/auth/me` 返回已登录、`/api/booths` 正常下发。M17 的 `sw.js` 用手工版本号 `CACHE_VERSION`，之后几次前端改动都没有改 `sw.js`，浏览器不会安装新 SW；旧 SW 对 index.html/JS 采用 Stale-While-Revalidate，于是：
1. 部署后第一次打开：旧缓存前端 + 新后端，`/api/config` 已删除 `entrances`，旧 `renderTopAndKpis` 抛出 `Cannot convert undefined or null to object`，渲染中断。
2. 后台回填后缓存变成「旧 index.html + 新 app.js/核心脚本」（`route_editor_list.js` 不在旧 index、也不在预缓存清单），页面在调用任何 API 前就崩溃，持续空白。

## 目标
- 每次部署后，在线打开的页面与当前 API 版本一致；不依赖人工改版本号。
- 离线仍能打开上一次完整缓存的版本。
- 启动失败时不留空白：自动修复一次缓存，仍失败则显示明确的恢复面板。
- 会话真的失效时明确提示重新登录；身份接口失败（网络/部署）时不清空本地清单与路线。

## 非目标
- 不改登录/会话存储机制（SQLite + GCS 快照，已验证跨重启有效）。
- 不改 IndexedDB 离线队列。

## 验收
- `sw.js` 与 `index.html` 下发时带同一内容哈希构建号，任一 static/data 文件改动即变化。
- `index.html` 引用的所有同源脚本/样式都在 SW 预缓存清单内且文件存在。
- 本机模拟：A 版本登录 → 部署 B 版本 → 第一次打开即为 B 且已登录；旧版 SW → 修复版：最多一次异常打开，第二次恢复；服务器不可达时离线打开正常。
