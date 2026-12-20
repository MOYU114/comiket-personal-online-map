---
phase: phase-m39-m37-m34
specs:
  - specs/m39-remove-venue-doors
  - specs/m37-user-route-first
  - specs/m34-route-endpoints
branch: test/integration
scope: editor
reviewed_commit: 9330a3c71f9b72b6b7ffef72408a3143cf0d0389
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-20T15:23:16+08:00
screenshots_exempt: 后端接口与动线编辑流程联合评审，浏览器 375px/1440px 回归已通过本机验证
---

# M39 / M37 / M34 联合提审

## 实现摘要

- 保留 M39 去固定馆门逻辑与 M37 用户站序优先编辑。
- 保留 M34 起点、终点、空清单和跨馆路线接口。
- 统一已存票种、起终点与动线编辑版本的上下文，修复非默认票种下添加途经点和拖拽控制线触发 409 的问题。

## 验证

- python3 -m unittest tests.test_m20_route_editor tests.test_m29_waypoints tests.test_m34_endpoints tests.test_m37_route 通过。
- 真实 HTTP 回归覆盖 GET /api/route、连续 POST /api/route/preview（途经点与控制点）和 POST /api/route/confirm，已确认 am 票种全程 200，确认后重读保留途经点。
- 赛道 A 双环境 GitHub CI 已通过。

#### 功能截图

本阶段浏览器 375px 与 1440px 回归已执行，未附本机截图。

## Round 1 独立审查（Gemini）

- **审查基线**：`9330a3c71f9b72b6b7ffef72408a3143cf0d0389`（实际实现方为 Codex；GitHub Actions `50594481332` `with-pymupdf` / `without-pymupdf` 双环境通过；相对 `origin/main` `64f2e28` 0 合并冲突）。
- **核心核查**：
  1. **M39 取消固定出入口**：`backend/hall_entrances.py`、`static/core/hall_entrances.js`、`static/hall_entrances.css` 及固定门配置清理干净（代码库无 `hall_entrances` 残留），保留实体障碍、跨馆转场、半格定位与手绘路径，符合宪章决策。
  2. **M37 用户路线优先与策略重排**：`static/core/route_editor_ui.js` 已消除 `editor.visible()` 报错；双端 `route_groups` 支持 `heat`/`smart`/`strict`/`shortest` 与不相邻槽位重排、顺路插入、估算热度标识与取消/超时预览，无显式起点时不钉死用户首站。
  3. **M34 自定义起终点**：摊位/泳道起终点与无门主线一致，无旧门回退残留。
  4. **动线编辑 409 锁死修复**：`backend/server.py` 对空 `ticket` 不再替换默认 `"early"` 篡改读取上下文；`backend/route_plan.py` 将 `start`/`end` 纳入 `_version` 并保持读/预/确上下文同源，新增真实 HTTP `am` 票种连续预览（`visits` + `controls`）与确认全 200 回归测试。
  5. **合规性**：无 M30/M31/M32/M35 回退，架构文档、API 文档与 Spec 四件套同步到位，无隐私/CSP 违规。
- **结论**：通过，准予通过看板脚本开 PR 合入 `main`。

### 主管终审 · 走 GitHub PR（2026-12-20 15:23 开单）
合入脚本把本单做成 PR（分支 `merge/phase-m39-m37-m34`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
