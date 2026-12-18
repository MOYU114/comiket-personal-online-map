# M1 · Task Roadmap

- [x] 新增 `static/manifest.json`、`static/icon.svg` 及移动端 `viewport-fit=cover` / `theme-color` 安全区 meta 标签，并在 `backend/server.py` 补全 `.json` / `.webmanifest` / `.svg` 静态 MIME 映射
- [x] 新增独立样式文件 `static/mobile.css`（在 `styles.css` 后引入），实现 `< 768px` 紧凑单行顶栏、底部 3-Tab 导航栏、侧滑工具抽屉、Bottom Sheet 样式与全宽移动端弹窗（`>=44px` 触控热区 + `16px` 输入框防 iOS 缩放），桌面端（`>= 900px`）零回归
- [x] 在 `static/index.html` 与独立控制器 `static/mobile.js` 接入底部 Tab 切换（`map` / `route` / `list`）、侧滑工具抽屉、定位自动切回地图 Tab 与 Bottom Sheet 现场打卡增强
- [x] 在 `static/mobile.js` 实现 Pointer Events 多点触控状态机（单指平移、双指捏合围绕中点缩放 + 平移、双击 `1x ↔ 2.8x` 切换），无缝兼容 `window.MapViewport`（M2）与既有缩放接口
- [x] 新增 `tests/test_mobile_ui.py` 自动化测试（PWA 资产、安全头、严格 CSP 零内联 `onclick=`、Node 多点触控手势单测）并同步更新 `specs/m1-mobile-ui/testing.md`
