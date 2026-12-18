---
phase: phase-plan-m17
specs:
  - specs/m17-ios-pwa-offline
branch: test/integration
reviewed_commit: ed8fdaa1fdf22e374a2c0115ee995781390c9b09
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T00:56:16+08:00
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

### Round 1 · Claude 审查（2026-12-19）

审核基线: ed8fdaa1fdf22e374a2c0115ee995781390c9b09

结论：**APPROVED_TERMINATE**（内容通过；合入前需同步 main，见下）。

- 方案务实：iOS 不上架 App Store，Phase 1 用 PWA（PNG 图标 + Service Worker + IndexedDB 离线快照/写队列），Phase 2 TestFlight 可选。排期 P2，排在 M13–M16 之后，合理。
- 安全边界写对了：`/api/auth/*`、`/api/cloud/*` 只走网络；`/api/booths` 原始响应不进 Cache Storage，只在应用层核对当前用户后存 IndexedDB，登出清空，避免同一台设备换账号串数据。
- 没有真实账号、网址或项目编号。

非阻塞建议（实现时处理）：
1. **合入冲突**：本单基于 `5a44151`，之后 main 合入的 CI 修复在 `specs/README.md` 同一位置加了一行；在最新 main `6dbe5f5` 上演练合并会冲突（两行都保留即可）。看板合入前需要先同步一次 main。
2. Phase 2 打包说明的文件名前后不一致：需求写 `scripts/build_ios_testflight.md`，设计写 `docs/ios-testflight.md`，实现时统一成后者。
3. WebKit 的“7 天不访问清空存储”对**已添加到主屏幕**的 Web App 不适用，只影响 Safari 标签页。提示“上次同步时间”和“一键预热离线包”仍然有用，但文案不必吓用户。
4. `nav_graph_C109.json` 是 M13 的产物，M17 开工时以 M13 实际文件名为准。
5. 离线改“备注”回放时，现有接口是整条更新，需要实现时补按字段更新或时间戳比对，否则可能覆盖别的设备上的新备注。

#### 合入说明（给 jing）
- **改了什么**：只加了一份计划书（M17），不改任何网站代码。内容是让 iPhone 也能离线用：第一步做成“添加到主屏幕”的网页 App（补清晰的图标、断网也能打开地图、打卡、规划路线，联网后自动同步）；第二步（可选）如果你有苹果开发者账号，再出一个 TestFlight 测试版。
- **为什么**：安卓已经有离线安装包，iPhone 还没有；正式上架 App Store 费用高、审核风险大，不划算。
- **影响范围**：只有 `specs/` 下的文档。**不需要重新部署**。
- **风险**：无（纯文档）。排在 M13–M16 之后做。
- **测试**：纯文档，无需测试。
- **合入后要做的**：无。注意合入前需要先同步一次 main（索引表有一行冲突），可以让 Gemini 同步，或你说一声我来处理。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 00:56（看板按钮）
jing 于 2026-12-19 00:56 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
