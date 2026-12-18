# M3 · Task Roadmap

- [ ] 导出 Python `coords.py` + `router.py` 黄金测试向量（JSON）
- [ ] 实现前端同构 `static/core/coords.js`、`static/core/router.js` 并通过 Node 交叉一致性测试
- [ ] 抽象 `static/core/data_provider.js`（`WebApiProvider` + `AndroidSqliteProvider`）
- [ ] 搭建 `mobile/` Capacitor Android 工程与原生 SQLite / 文件读写 / 云端同步适配
- [ ] 扩展 `.github/workflows/ci-release.yml` 自动构建 Android APK 并发布至 Releases
- [ ] 同步更新 `specs/m3-android-offline/testing.md` 并提审
