---
phase: fix-android-offline-sync
specs:
  - specs/fix-android-offline-sync
branch: test/integration
reviewed_commit: eaf9131ef0e673e411334b69a847caf6940b57fa
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: gemini
release_revision: ""
release_url: ""
updated_at: 2026-12-20T19:14:37+08:00
---

# 评审记录：Android 离线 APK 按钮清理、免登录 Google 表格导入与本地 CSV 导出

## 1. 变更摘要
- **清理离线 APK 不可用按钮（`static/core/route_native.js`、`static/mobile.css`）**：隐藏仅后端/账号相关按钮（`退出登录`、`修改密码`、`导出路线图 PDF`、`刷新热度` 及账号区），并补齐 `.drawer-action-btn:disabled` 置灰样式。
- **免登录 Google 表格导入（`static/core/route_native.js`）**：保留抽屉与顶部云同步入口并更名为「☁️ 从 Google 表格导入」，仅接受 `https://docs.google.com/spreadsheets/d/<ID>` 白名单链接或合法表格 ID，优先经 Capacitor 原生 `CapacitorHttp` 拉取 CSV（绕开 WebView CORS），支持「拉取并合并（保留已买）」与「拉取并覆盖」，记住上次链接在 `localStorage`，且对未公开表格返回清晰引导提示。
- **本地 CSV 导出与导入兼容（`static/core/route_native.js`、`static/app.js`、`static/index.html`）**：拦截 `/api/export/csv` 改为调用本机 `provider.exportCsvText()` 生成 UTF-8 BOM CSV，经 Capacitor `Filesystem` + `Share` 调起安卓原生分享/保存面板（缺失插件时回退 Blob 下载）；扩充 `#csvFileInput` 的 `accept` 属性以兼容安卓系统文件选择器。

## 2. 核验结果
- `node --check static/core/route_native.js static/app.js`：通过。
- `tests/test_m3_android_offline.py`（5/5，含新增 `test_t3_5_native_offline_gsheet_pull_and_csv_export`）：通过。
- `scripts/agent_guard.py check-spec`、`check-privacy`、`check-review` 与全量 56 模块单测：通过。
- 无内联事件（严格遵守 CSP），所有弹窗文本使用 `textContent` 防 XSS，仅允许 `docs.google.com` HTTPS 白名单。

### 主管终审 · 走 GitHub PR（2026-12-20 19:14 开单）
合入脚本把本单做成 PR（分支 `merge/phase-fix-android-offline-sync`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
