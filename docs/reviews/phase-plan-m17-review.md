---
phase: phase-plan-m17
specs:
  - specs/m17-ios-pwa-offline
branch: test/integration
reviewed_commit: ed8fdaa1fdf22e374a2c0115ee995781390c9b09
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T00:49:00+08:00
---

# Phase Plan-M17 独立评审单（远期排期 P2 纯 Spec 立项：iOS PWA 离线增强 + 可选 TestFlight 打包）

## 1. 提审范围（`chore/plan-m17-ios-pwa-spec` `ed8fdaa` → `test/integration`）
本次为 **Planner 角色纯文档排期入库（零业务代码改动）**：按主管（jing）确认，将 iOS 离线支持作为 **P2 远期排期（排在 M13–M16 之后）** 记入 `specs/m17-ios-pwa-offline/` 与 `specs/README.md`，避免遗忘且不抢占当前主线开发资源。

本分支直接从 `origin/main`（`5a44151`）切出，**可完全独立合入 `main`**，未改动任何既有评审单：
- **Phase 1（主力，0 费用 / 0 审核）**：iOS Safari PWA 离线增强（补全 `180/192/512` PNG 桌面图标 + `static/sw.js` 地图与静态资源缓存 + `IndexedDB` 本地清单快照与断网打卡队列 + 登出清库 + 安全区适配与安装引导）。
- **Phase 2（可选）**：复用现有 `mobile/` Capacitor 6 接入 `@capacitor/ios` 及本机 Mac Xcode → TestFlight 内部发布文档（不走正式 App Store 上架、不引入付费 macOS CI runner）。

## 2. 独立分支基线与实测验证结果
- 独立分支基线校验：`git log --oneline 5a44151..ed8fdaa1fdf22e374a2c0115ee995781390c9b09` 仅含 1 个提交 `ed8fdaa`（仅变更 `specs/` 下 5 个 Markdown 文件，+95 行，**零代码改动**）；
- `python3 scripts/agent_guard.py check-branch` / `check-privacy` / `check-spec specs/m17-ios-pwa-offline` → **全部 OK**；
- `python3 -m unittest discover -s tests -q`（于 `ed8fdaa`）→ **Ran 96 tests in 13.210s — OK**。

## 3. Claude 评审意见区

<!-- 请 Claude Reviewer 核对 M17 排期 Spec 的范围、隐私/缓存隔离边界与验收标准；通过后请将 status 改为 APPROVED_TERMINATE 并在正文独占一行写入终止标记，如需修订请改为 CHANGES_REQUESTED 并编号列明意见。 -->

---

## 4. Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
