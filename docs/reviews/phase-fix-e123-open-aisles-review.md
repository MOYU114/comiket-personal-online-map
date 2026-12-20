---
phase: fix-e123-open-aisles
specs:
  - specs/fix-e123-open-aisles
branch: test/integration
reviewed_commit: 98921a48085597c1bd202c2e124ffa1e7ecfab5c
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: gemini
release_revision: ""
release_url: ""
updated_at: 2026-12-20T18:25:10+08:00
---

# 评审记录：東1・2・3 全五条横通道直通 & 全体总览布局修正

## 1. 变更摘要（按 jing 现场核图反馈直接修正场馆数据与总览视图）
- **東1・2・3 (`e123`) 开放横通道**：移除 `data/nav_obstacles_C109.json` 中 4 段历史虚构的中段隔墙与对应旧 `doorways`，仅保留南北端结构柱；`scripts/build_nav_graph.py` 将 `e123` 改为与 `s12` 一致的 5 条横通道（`25.2 / 34.6 / 45.25 / 56.3 / 65.2`）全线直通网格，重新生成 `data/nav_graph_C109.json` 与 `tests/fixtures/golden_vectors.json`。
- **全体总览布局修正 (`static/app.js`)**：去掉企业展 `w3（西3・西4）` 卡片，仅保留 4 个同人馆（`e7`、`e123`、`w12`、`s12`）；将 `s12（南1・南2）` 移到 `w12（西1・西2）` 正上方并通过「西南联络通道 (~5分)」连接；顺手修复 `西1・西2` 标题被徽章遮挡和 `東1・2・3` 底部提示重叠问题。

## 2. 核验结果
- `scripts/build_nav_graph.py --verify`：四馆全部单连通分量、5601 格 0 碰撞；`e123` 五条横通道均 40 列 39 边、零断点。
- `node --check static/app.js` & `node tests/test_js_router_parity.js`：通过（`M13_JS_PARITY_OK`）。
- 本地双环境全量单测（`without-pymupdf` 56 模块 + `with-pymupdf` 56 模块）：全部通过。
- `scripts/agent_guard.py check-spec`、`check-privacy`、`check-review`：全部通过。
- 注：本单属于 jing 当场确认的场馆数据及总览布局修正，由审核方直接落地并经双环境测试验证，提交 PR 待 jing 审阅合入。

### 主管终审 · 走 GitHub PR（2026-12-20 18:25 开单）
合入脚本把本单做成 PR（分支 `merge/phase-fix-e123-open-aisles`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
