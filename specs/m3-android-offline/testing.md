# M3 · 测试文档

## 1. 测试用例清单
| 编号 | 场景 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T3-1 | Python/JS 同构引擎一致性 | 共享黄金测试集（24 组全馆展位坐标 + 6 组 `smart`/`strict`/`shortest`/`custom` × `early`/`am`/`pm` 算路场景）输出 100% 一致（误差为 0） | ✅ 通过 |
| T3-2 | SQLite 离线读写与重启持久化 | Node 22 原生 `node:sqlite` 落盘文件实测：离线 CSV 导入、公式注入中和、增删改、勾选「已买」、离线算路、Markdown 导出、关闭并重新打开 SQLite 文件冷启动后数据与 `sync_version` 完整保留 | ✅ 通过 |
| T3-3 | 联网双向同步与冲突保护 | Offline-First 本地覆盖云端（`policy: "local_overrides_cloud"`）；未显式确认 `confirmOverwrite: true` 时拒绝从云端覆盖本地，防止静默丢数据 | ✅ 通过 |
| T3-4 | 移动端资源同步隐私门禁与 CI APK 构建配置 | `scripts/sync_mobile_assets.py` 完整打包纯 SVG 底图与同构 JS、改写相对路径、零个人数据/密钥泄漏；`.github/workflows/ci-release.yml` `android-apk` Job 与 Capacitor 配置校验通过 | ✅ 通过 |

## 2. 实测记录（分支 `feat/m3-android-offline` · `2026-12-18 21:15 +08:00`）
- 执行命令：
  ```bash
  python3 scripts/agent_guard.py check-branch \
    && python3 scripts/agent_guard.py check-privacy \
    && python3 scripts/agent_guard.py check-spec specs/m3-android-offline \
    && python3 -m unittest discover -s tests -v \
    && node --check static/app.js \
    && node --check static/mobile.js \
    && node --check static/core/map_viewport.js \
    && node --check static/core/coords.js \
    && node --check static/core/router.js \
    && node --check static/core/data_provider.js
  ```
- 结果：**47 / 47 PASS**（`7.984s`），全量 `node --check` 与隐私/Spec 门禁通过。

- **集成回归（`test/integration` 合并 archive + M8 + M9 + M3 + M4 + M5）· `2026-12-18 22:22 +08:00`**：
  - 升级 `static/core/coords.js` 对齐 M8 `data/booth_cells_C109.json` 精确查表与 `pyRound` IEEE-754 精确舍入，同步 `scripts/sync_mobile_assets.py` 与 `tests/fixtures/golden_vectors.json`；
  - `python3 -m unittest discover -s tests -v` → **74 / 74 PASS**（`11.033s`，Python/JS 24 组坐标 + 6 组路线场景 100% 零漂移对齐）。
- **Phase 2 Round 1 评审修复（`fix/phase-2-review` · R3 + R6）· `2026-12-18 22:41 +08:00`**：
  - **R3**：`AndroidSqliteProvider.init()` 与 `loadConfig()` 在浏览器/Capacitor 离线环境自动 `fetch("./data/booth_cells_<EVENT>.json")` 并注册至 `ComiketCoords.setBoothCells(parsed, eventCode)`；新增脱离 Node `fs` 的纯浏览器 VM 回归测试 `test_r3_offline_browser_branch_loads_m8_booth_cells_without_node_fs`（验证 `東2 ス-27ab` 离线解析为 `exact: true, 66.59, 31.35`）；同步修复 `createWebApiProvider` 的 `...opts` 覆盖 `headers` 顺序。
  - **R6**：提交 `mobile/package-lock.json` 锁定 Capacitor 依赖供 `npm ci` 复现构建，并在 `.github/workflows/ci-release.yml` 补全 `on.workflow_dispatch`（注：本地 `gh` 未登录 GitHub 账号，待推送后可在 GitHub Actions 页面触发一次 `workflow_dispatch` 补录线上 APK 构建链接）。
  - 全量验证：`python3 -m unittest discover -s tests -v` → **78 / 78 PASS**。
