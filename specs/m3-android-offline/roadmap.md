# M3 · Task Roadmap

- [x] 导出 Python `coords.py` + `router.py` 黄金测试向量（`scripts/export_golden_vectors.py` → `tests/fixtures/golden_vectors.json`）
- [x] 实现前端同构 `static/core/coords.js`、`static/core/router.js` 并通过 Node 交叉一致性测试（24 展位 + 6 场景 100% 零误差）
- [x] 抽象 `static/core/data_provider.js`（`WebApiProvider` + `AndroidSqliteProvider` + `createCapacitorSqliteDriver` + Offline-First `sync_version` 本地覆盖云端策略）
- [x] 搭建 `mobile/` Capacitor Android 工程与资源同步脚本（`mobile/package.json`、`mobile/capacitor.config.json`、`mobile/scripts/setup-android.sh`、`scripts/sync_mobile_assets.py`）
- [x] 扩展 `.github/workflows/ci-release.yml` 增加 `android-apk` 自动构建并上传 Artifact / Release
- [x] 同步更新 `specs/m3-android-offline/testing.md`（待 M6 过审合入 `main` 后合入 `test/integration` 提审 Claude）
