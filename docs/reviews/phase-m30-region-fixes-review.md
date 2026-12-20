---
phase: phase-m30-region-fixes
scope: editor
scope_exempt:
  - static/core/idb_store.js: 区域快照与待发队列需要原子读写
  - static/core/region_store.js: M30 编辑器持久化与重放
  - static/core/region_editor.js: M30 选格互斥
specs:
  - specs/m30-region-fixes
branch: test/integration
reviewed_commit: 4e300a43f0365171ca1e473b728b81aed1f7dfac
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: codex
screenshots_exempt: 无布局变化，两端交互经浏览器验证
release_revision: ""
release_url: ""
updated_at: 2026-12-20T12:06:00+08:00
---
# M30 区域修复独立提审

请原 Claude 窗口独立审核跨页事务、冷启动各图重放和加摊互斥。以 main 7df6592 为基线，不依赖 M32。旧单保持原状。集成仅应用本单差异，避免带入 M31/M35 评审冲突。

特性 run-tests 双环境通过（122.65 秒），CI 50578533448 两项 verify 成功。隔离集成 f6838e82b417af193170b3d25909015b903b411d 双环境各 47 模块通过（90.61 秒），M30 双端浏览器 14.43 秒通过。本机采样 40 摊 511.09 ms，超过 500 ms，按 jing 指示以严格 CI 为准，未更改阈值。定向验收见 specs/m30-region-fixes/testing.md。
