# Fix: Android 离线 APK 按钮清理、免登录 Google 表格拉取与本地 CSV 导出

## 背景与目标
Android 离线伴侣 APK 定位为「纯离线看图 + 现场打卡（已买）」，无需账号登录；用户主要在网页端维护清单，通过 Google Sheets 分享链接或本地 CSV 将清单导入手机。

之前 APK 存在三处问题：
1. `btnExportPdf`、`btnLogout`、`btnPasswordModal`、`btnRefreshHeat` 在抽屉里被设为 `disabled` 却未隐藏或置灰，看起来像正常按钮但点击无反应。
2. `btnCloudSync` 被直接禁用，无法从 Google 表格导入清单。
3. 「📥 导出 CSV」链接指向后端 `/api/export/csv`，离线 APK 里无法导出。

## 验收标准
- APK 模式下隐藏无需登录/仅后端可用的按钮与账号区，抽屉界面干净无假按钮。
- 「☁️ 从 Google 表格导入」免登录即可通过 Google Sheets 分享链接（公开只读）拉取 CSV 并合并或覆盖写入本机 SQLite，且记住上次链接。
- 「📥 导出 CSV」在 APK 中通过 `provider.exportCsvText()` 生成 UTF-8 BOM CSV 并调用 Capacitor `Filesystem` + `Share`（浏览器回退 Blob）导出。
- 「📤 导入 CSV」在安卓文件选择器放开 `text/comma-separated-values,text/plain` 避免 `.csv` 被置灰。
