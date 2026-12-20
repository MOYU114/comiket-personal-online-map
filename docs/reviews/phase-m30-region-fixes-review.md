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
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: codex
screenshots_exempt: 无布局变化，两端交互经浏览器验证
release_revision: ""
release_url: ""
updated_at: 2026-12-20T13:03:21+08:00
---
# M30 区域修复独立提审

请原 Claude 窗口独立审核跨页事务、冷启动各图重放和加摊互斥。以 main 7df6592 为基线，不依赖 M32。旧单保持原状。集成仅应用本单差异，避免带入 M31/M35 评审冲突。

特性 run-tests 双环境通过（122.65 秒），CI 50578533448 两项 verify 成功。隔离集成 f6838e82b417af193170b3d25909015b903b411d 双环境各 47 模块通过（90.61 秒），M30 双端浏览器 14.43 秒通过。本机采样 40 摊 511.09 ms，超过 500 ms，按 jing 指示以严格 CI 为准，未更改阈值。定向验收见 specs/m30-region-fixes/testing.md。

## Round 1 独立审查（Gemini）

- **审查对象**：`4e300a43f0365171ca1e473b728b81aed1f7dfac`（12 文件，+285/-65；相对 `origin/main` `3fe4f59` 无合并冲突）。
- **核心核查**：
  1. **跨标签页原子读写（`static/core/idb_store.js`）**：`updateMeta` 在单个 `readwrite` 事务中同步完成 `get -> reduce -> put`，异常时 `tx.abort()` 并透传原始错误；内存实现同步对齐。
  2. **迟到回包、冷启动重放与账号隔离（`static/core/region_store.js`）**：通过 Web Locks（及进程内队列降级）串行化上传，事务外发网络请求、事务内比对 `generation` 与 `localRevision` 防迟到回包吞掉新写或删除，兼容旧无 `localRevision` 队列；`reset()` 使旧实例 `live(s)` 立即失效，切号不串写；`restore()` 在 `loadUserData()` 拿到配置后非阻塞调用，不阻塞 M31 启动且自动覆盖含 M32 `s12` 在内的各图待发队列。
  3. **双向互斥（`static/app.js`、`static/core/region_editor.js`）**：正向 `canStartBoothEdit()` 覆盖 `ComiketMapPickBooth`、加摊/编辑/粘贴/分享/图选入口，不清空区域草稿与撤销栈；反向 `prepare()` 阻止在加摊或动线编辑期间进入区域选格。
  4. **合规与 CI**：符合产品宪章与隐私/CSP 约束，架构文档 `docs/architecture/map-ui.md` 与 Spec 四件套同步到位；目标提交 `4e300a4` GitHub Actions CI `50578533448`（`with-pymupdf` / `without-pymupdf`）双环境通过；本机 40 摊 511.09 ms 属已知本机负载波动，以远端严格 CI 为准，不阻断。
- **结论**：通过，准予开 PR 合入 `main`。

### 主管终审 · 走 GitHub PR（2026-12-20 13:03 开单）
合入脚本把本单做成 PR（分支 `merge/phase-m30-region-fixes`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
