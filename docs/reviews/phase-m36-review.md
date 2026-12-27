---
phase: phase-m36
specs:
  - specs/m36-offline-drafts
branch: test/integration
scope: offline
reviewed_commit: 679e1d293eac4611c8f13a9a5cd2021ca62fdbf0
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: PENDING
reviewer: gemini
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-20T15:24:00+08:00
screenshots_exempt: 离线草稿与联网恢复流程评审，375px/1440px 浏览器回归已通过本机验证
---

# M36 离线草稿联合提审

## 实现摘要

- 保持本地首画、离线草稿、票种变化重建和迟到响应隔离。
- 明确本地 route 与服务端 route 的边界，联网恢复先刷新服务端 edit.version，在线编辑不再发送前端本地哈希到 /api/route/preview。

## 验证

- python3 -m unittest tests.test_m36_assets tests.test_m20_editor_state tests.test_m21_offline tests.test_pwa_offline 通过 37 项。
- 新增回归确认在线状态下本地基线返回 ROUTE_BASELINE_REQUIRED 且不发请求。
- 赛道 C 双环境 GitHub CI 已通过。

#### 功能截图

本阶段浏览器 375px 与 1440px 回归已执行，未附本机截图。

## Round 1 独立审查（Gemini）

- **审查基线**：`009dba4e44edd9cce81bfdcb6ea98cd8b7ae5ae1`（实际实现方为 Codex；GitHub Actions `50594520548` `with-pymupdf` / `without-pymupdf` 双环境通过；相对 `origin/main` `64f2e28` 0 合并冲突）。
- **核心核查**：
  1. **M31 启动逻辑保护**：`static/core/pwa_startup.js` 仅增加 1 行 `ui.config !== cfg` 防御条件，完全保留 M31 启动与慢请求隔离语义，不破坏 M30 区域重放与 M32 四馆资源预缓存。
  2. **离线草稿与四馆缓存**：`static/core/idb_drafts.js` 严格按账号/届次/日期隔离并过滤跨届摊位，正确处理旧版迁移、未来版只读保护与 M29 手绘路径/7 分钟停留恢复；375px 全屏编辑收起离线连接浮层防遮挡。
  3. **动线编辑 409 在线/离线基线隔离**：三层防护完整落地（`static/app.js` 在线态不以本地离线对象覆盖服务端基线、`static/core/route_editor_ui.js` 遇本地基线先触发 `refresh()`、`static/core/data_provider.js` 拦截在线本地基线直接返回 `ROUTE_BASELINE_REQUIRED` 不发 `/api/route/preview`），并有对应回归用例覆盖。
  4. **合规性**：文档、SW/Capacitor 资源清单与 Spec 四件套同步到位；本机 40 摊 1134.44ms 并发波动已如实记账，以远端严格 CI 为准不阻断；待赛道 A 合入 `main` 后由审核方解决少量接线冲突再开 PR。
- **结论**：通过，准予按 A → C → B 顺序合入 `main`。
- **增量复核（Gemini）**：已独立复核增量提交 `009dba4..679e1d2`（`route_editor_ui.js` 允许刷新期间编辑已就绪服务端基线，保留在线本地基线拦截；补跑 375px/1440px 离线恢复浏览器测试通过；GitHub Actions `50596930587` 双环境通过），确认终审基线 `679e1d293eac4611c8f13a9a5cd2021ca62fdbf0` 通过。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
