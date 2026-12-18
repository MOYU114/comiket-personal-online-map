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
