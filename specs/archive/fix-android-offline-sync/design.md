# 设计说明：Android 离线 APK 免登录导入与本地导出

- `static/core/route_native.js`：
  - `googleSheetCsvUrl(raw)`：严格白名单仅允许 `https://docs.google.com/spreadsheets/d/<ID>...` 或合法表格 ID，自动保留 `gid` 并转换为 CSV 导出地址。
  - `fetchGoogleSheetCsv(rawUrl, options)`：优先走 Capacitor 内置 `CapacitorHttp.get`（原生 OkHttp，避免 WebView CORS 拦截），检测 HTML 登录页并返回清晰引导提示。
  - `exportNativeCsv(provider, options)`：调用 `provider.exportCsvText()` 补 UTF-8 BOM，优先通过 `@capacitor/filesystem` + `@capacitor/share` 写入缓存目录并调起安卓原生分享/保存面板，缺插件时回退 Blob 下载。
  - `connect(provider, hooks)`：隐藏 `btnLogout`、`btnPasswordModal`、`btnExportPdf`、`btnRefreshHeat` 及 `#mobileDrawerAccountActions`；将 `btnCloudSync` 改接免登录 Google 表格导入弹窗（纯 DOM 构建，零内联事件，无 XSS）；拦截 `a[href="/api/export/csv"]` 触发本地导出。
- `static/app.js`：离线启动时向 `ComiketRouteNative.connect` 传入 `{ reload: loadUserData, toast: showToast }`。
- `static/index.html`：`#csvFileInput` 增加 `text/comma-separated-values,text/plain` 兼容安卓文件选择器。
- `static/mobile.css`：补齐 `.drawer-action-btn:disabled` 置灰样式。
