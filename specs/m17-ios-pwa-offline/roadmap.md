# M17 任务路线图（Task Roadmap · P2 远期排期）

- **目标实现分支**：`feat/m17-ios-pwa-offline`（排在 M13–M16 之后按需启动）
- **预期评审文档**：`docs/reviews/phase-m17-p1-review.md`（Phase 1 分期评审，`spec_partial: true`；Phase 2 TestFlight 暂不实施）

## Phase 1：iOS PWA 离线增强（主力方案）
- [x] **T1 图标与 Manifest 补全**：生成 `icon-180.png` / `icon-192.png` / `icon-512.png`，更新 `static/index.html` 与 `static/manifest.json`，复核 iOS Standalone 安全区 CSS。
- [x] **T2 Service Worker 静态与地图缓存**：实现 `static/sw.js` 与 `backend/server.py` `/sw.js` 路由（含严格不缓存 `/api/auth/*` 与版本化缓存清理）。
- [x] **T3 IndexedDB 离线快照与写队列**：扩展 `static/core/data_provider.js` 支持 Web 端离线读清单、离线打卡入队、恢复网络重放同步及登出清库。
- [x] **T4 iOS 安装与预热引导 UI**：新增可关闭的 Safari「添加到主屏幕」引导及「预热离线地图包」状态提示。
- [x] **T5 自动化测试与真机验收**：补齐 `tests/test_pwa_offline.py` 与前端离线逻辑测试，使用 iPhone Safari 真机飞行模式验证。

## Phase 2：Capacitor iOS TestFlight（按需可选）
- [ ] **T6 Capacitor iOS 工程脚本与打包指南**：在 `mobile/` 接入 `@capacitor/ios` 并编写本地 Mac Xcode → TestFlight 内部发布文档。
