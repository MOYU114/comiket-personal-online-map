# Task Roadmap

- [x] `static/core/route_native.js` 实现免登录 Google 表格拉取、本地 CSV 导出与离线按钮隐藏
- [x] `static/app.js` 传入离线刷新与 Toast 回调；`static/index.html` 与 `static/mobile.css` 补齐安卓文件选择和禁用态样式
- [x] `tests/test_m3_android_offline.py` 新增离线 Google 表格 URL 白名单、拉取、CSV 导出与按钮隐藏单测
- [x] 跑通双环境单测与隐私门禁，合入后由 CI 重编新版离线 Android APK
