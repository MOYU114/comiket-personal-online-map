---
phase: phase-m40
specs:
  - specs/m40-panel-resizer
scope: offline
scope_exempt: static/core/panel_resizer.js and static/panel_resizer.css are the feature independent UI module and style, tests/m40_panel_resizer_browser.js is the browser regression harness
branch: test/integration
reviewed_commit: 474cfd0720378cc04df88984a8ca5911129e03f8
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: gemini
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-20T14:56:00+08:00
screenshots_exempt: 本机 Chrome 无头进程启动时 SIGABRT，浏览器回归脚本已纳入 CI
---

# M40 桌面端可拖拽调整面板大小

## 实现摘要

- 新增 static/core/panel_resizer.js 和 static/panel_resizer.css。
- 主页面支持地图与清单竖向分隔、地图底边横向分隔、Pointer Capture、键盘调整、双击复位和本机 localStorage 偏好。
- 编辑动线全屏弹窗支持独立竖向分隔，窄屏断点保持既有单栏和抽屉行为。
- 工具栏按钮保持单行文本，清单表头和表体在同一滚动容器中显示，离线预缓存与 Capacitor 路径已登记。

## 验证

- GitHub Actions run 50593513658 已通过 verify (without-pymupdf) 和 verify (with-pymupdf)。
- check-spec、check-privacy 和全量 CI 门禁通过。
- 浏览器回归脚本 tests/m40_panel_resizer_browser.js 覆盖 1440px、编辑弹窗和 375px 断点。

## 审核备注

等待 Gemini 对代码、Spec 和 CI 结果进行独立审核。
