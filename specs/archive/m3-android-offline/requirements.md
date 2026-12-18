# M3 · Android 离线 App + 本地 SQLite + 双通道备份 — 需求文档

## 1. 目标
打造可在 Comiket 场馆完全断网环境下稳定使用的 Android App：共享 Web 端全部 UI 与矢量地图能力，本地采用原生 Android SQLite 持久化，并支持本地文件导入导出与联网云端双向同步，且纳入自动化多端发布流水线。

## 2. 功能范围
1. **离线运行能力**：内置矢量底图与纯客户端坐标/寻路引擎，零网络即可完成浏览地图、增删改摊位、切换优先级、勾选「已买」、拖拽调序与实时重算路线。
2. **原生 Android SQLite 存储**：通过 Capacitor + `@capacitor-community/sqlite` 落盘手机本地 SQLite 数据库（表结构与服务端一致）。
3. **Offline-First 双通道数据导入导出与云备份**：
   - **本地优先（Source of Truth）**：手机本地 SQLite 始终作为权威最新版本；
   - **本地通道**：支持手机本地导入 `.csv` / `.json` 备份并导出本地快照；
   - **云盘/云端通道**：默认以本地离线最新版本推送覆盖云端/Google Sheets（若云端版本冲突或异常一律以本地覆盖）；仅在换机初始化等场景下由用户显式点击「从云端拉取覆盖本地」。
4. **多端统一 CI/CD 发布**：代码合入 `main` 后，GitHub Actions 自动同步发布 Web（Cloud Run）与 Android APK（GitHub Releases）。

## 3. 验收标准
- 飞行模式下打开 APK，可完整导入 CSV、查看高清矢量图、算路与打卡，重启 App 后数据无丢失；
- 前端同构 JS 寻路与坐标引擎通过与 Python 后端共享的黄金测试向量校验（误差为 0）；
- GitHub Actions 可稳定构建 Android APK 产物。
