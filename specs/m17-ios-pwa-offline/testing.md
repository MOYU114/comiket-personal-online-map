# M17 测试文档（Testing Plan & Verification Log）

## 1. 测试用例设计

| 用例编号 | 类别 | 验证内容与通过标准 |
| :--- | :--- | :--- |
| **TC-M17-01** | 静态资产与路由 | `GET /sw.js`、`GET /manifest.json`、`GET /icon-180.png`、`GET /icon-192.png`、`GET /icon-512.png` 均返回 `200` 及正确 MIME Type；`manifest.json` 为合法 JSON 且含 PNG 图标。 |
| **TC-M17-02** | 隐私与缓存隔离 | 校验 `static/sw.js` 策略显式排除 `/api/auth/*`、`/api/cloud/*` 与 `/api/booths` HTTP 缓存；登出逻辑触发本地 `IndexedDB` 清空。 |
| **TC-M17-03** | 离线写队列回放 | 模拟断网状态修改摊位 `bought` / `note`，验证 `pendingOps` 正确持久化；模拟网络恢复后按序重放并清空队列，无重复或丢失。 |
| **TC-M17-04** | 真机 iPhone Safari 飞行模式验收 | 在 iPhone Safari 添加到主屏幕 → 预热离线包 → 开飞行模式杀进程重开 → 正常显示三馆地图、半格高亮、打卡与路线规划；关飞行模式后自动同步回服务端。 |
| **TC-M17-05** | 回归与门禁 | `python3 -m unittest discover -s tests` 全绿；`agent_guard.py check-branch / check-privacy / check-spec specs/m17-ios-pwa-offline` 全部 OK。 |

## 2. 实测记录
- **2026-12-19（Planner 阶段）**：纯 Spec 四件套定稿，列入 P2 远期排期（排在 M13–M16 之后）；待正式开工实现后由 Coder Agent 补充实测日志。
