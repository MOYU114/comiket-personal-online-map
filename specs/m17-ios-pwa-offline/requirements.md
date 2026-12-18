# M17 需求文档：iOS 离线可用方案（PWA 离线增强 + 可选 TestFlight 打包）

> **排期优先级**：**P2（远期排期，排在 M13–M16 之后）**。当前优先保障核心地图、零穿墙寻路（M13）与编辑体验（M14–M16），待核心功能稳定后再择期落地。

## 1. 背景与目标
Android 端已通过 M3（Capacitor 6 + SQLite）支持原生离线 APK；iOS 端因苹果签名与 App Store 审核成本极高（年费 99 美元、Guideline 4.2 套壳拒审风险、Guideline 4.8 强制 Sign in with Apple、展会地图版权审核），不建议走正式 App Store 上架。
本模块提供务实的两档 iOS 离线支持：
- **Phase 1（必选，0 费用 / 0 审核）：iOS Safari PWA 离线增强**
  - 补全 iOS 桌面 PNG 图标（`180×180` / `512×512`），解决当前仅配置 `icon.svg` 导致「添加到主屏幕」显示网页截屏的问题；
  - 新增 Service Worker 静态资源与地图数据包缓存（3 张官方 SVG 底图、`booth_cells_C109.json`、`nav_graph_C109.json`、前端 JS/CSS）；
  - 结合浏览器 `IndexedDB`（复用 M3 `data_provider.js` 离线抽象）缓存用户参展清单，实现 Comiket 会场断网时仍可秒开、看图、打卡（标已买）、按离线同构引擎重算路线，联网后自动同步回服务端/Google Sheet；
  - 仅在 iOS Safari 非独立模式（`!window.navigator.standalone`）下提供轻量可关闭的「添加到主屏幕」引导条。
- **Phase 2（可选，面向已有苹果开发者账号的个人/好友小范围分发）：Capacitor 6 iOS TestFlight 打包脚本**
  - 在 `mobile/` 增配 `@capacitor/ios` 与 `scripts/build_ios_testflight.md` 本地 Mac Xcode 打包说明（不入 GitHub Actions macOS 付费 runner），供有 99 美元苹果开发者账号时快速产出 90 天有效期的原生 SQLite 离线 TestFlight 版本。

## 2. 非目标（Non-Goals）
- 不上架 Apple App Store，不接入 Sign in with Apple；
- 不支持免费 Apple ID 7 天重签直装模式（展会前易失效）；
- 不做 iOS 锁屏后台常驻 GPS 追踪（仅支持前台亮屏定位）。

## 3. 验收标准（Acceptance Criteria）
- **AC1 iOS 桌面安装体验**：iPhone Safari「添加到主屏幕」显示清晰的 `180×180` PNG 应用图标，从主屏幕启动为无地址栏全屏独立模式（`display: standalone`），安全区（刘海屏/底部指示条 `env(safe-area-inset-*)`）无遮挡。
- **AC2 断网可用性**：在线打开并同步一次数据后开启飞行模式，重新从主屏幕打开 App 可正常渲染三馆 SVG 地图、展示全部摊位与 M12 半格高亮、切换摊位「已买」状态、运行同构路线规划与动线回放。
- **AC3 离线修改回传**：飞行模式下修改的「已买」打卡与备注在恢复网络后可一键或自动同步至服务端，不静默丢数据。
- **AC4 缓存更新与防过期提醒**：版本升级时 Service Worker 能正确失效旧静态缓存；界面展示上次离线同步时间，提示参展前确认已刷新缓存（规避 iOS Safari 7 天未访问清缓存策略）。
- **AC5 零回归与隐私合规**：不破坏现有桌面端、Android Capacitor 版与 CSP 安全策略；`agent_guard.py` 与全量单测全绿。
