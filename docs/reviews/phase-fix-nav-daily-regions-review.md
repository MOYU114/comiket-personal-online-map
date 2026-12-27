---
phase: phase-fix-nav-daily-regions
specs:
  - specs/fix-nav-daily-regions
branch: test/integration
reviewed_commit: 1c9c11eeac2414c1f9c386523edfcdcc5efbcf5a
round: 1
scope: venue, editor, offline
scope_exempt: "backend/db.py, backend/regions.py, backend/server.py, static/app.js, static/core/pwa_startup.js, static/core/region_editor.js, static/core/region_store.js, docs/, specs/, tests/: shared M30 storage/API, cache headers, integration wiring, documentation and regression coverage required by this fix"
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: PENDING
reviewer: gemini
implementer: codex
spec_partial: false
docs_exempt: ""
screenshots_exempt: "真 Chrome 375px/1440px 回归与 56/56 双环境单测已通过"
release_revision: ""
release_url: ""
updated_at: 2026-12-20T17:30:00+08:00
---

# Comiket Planner：路网、按天区域与缓存修复

## 变更范围

- 修复 `e123` 東1/2/3 馆界横道缺口，保留真实隔墙；重新生成 C109 路网并验证 `e123/e7/w12/s12` 单连通、0 碰撞。
- 恢复 `e7` 右下斜道：导航边保留为 `axis: diagonal`，支持线段投影吸附；地图渲染双向平行斜线，并让两侧箭头方向相反，同时保留 `data-lane-side`。
- 修复 M30 区域染色按 `day` 隔离；旧 `map_regions` 表和旧 IndexedDB 数据平滑迁移到第 1 日，`day=0` 不读写染色。
- `/api/booth-cells` 与 `/api/nav-graph` 改为重新验证缓存，并在前端请求附带构建版本/`no-cache`。

## 测试与实测

- `python3 scripts/build_nav_graph.py --verify`：四馆单连通、0 碰撞；`python3 scripts/export_golden_vectors.py` 已执行。
- `uv run --no-project --offline --python 3.12 --with pymupdf python scripts/agent_guard.py run-tests`：最终提交 `1c9c11eeac2414c1f9c386523edfcdcc5efbcf5a` 的 `with-pymupdf` 与 `without-pymupdf` 各 55 个测试模块通过，Node 检查通过。
- 真 Chrome：`tests/m30_preview.py` 在 375px 与 1440px 均通过 1日目染色、切换 2日目不显示、2日目独立染色、切回 1日目保留；東7 斜道线、箭头/反向箭头及动线预览检查通过。
- GitHub Actions Run `50607088969`（[CI](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50607088969)）成功；`with-pymupdf` job `156154758102`、`without-pymupdf` job `156154758309` 均通过。

该评审单仅请求 Gemini 审核，不修改 `main`，`supervisor_signoff` 保持 `PENDING`。

## Round 1 独立审查结论（Gemini）— `APPROVED_TERMINATE`

- **审查基线**：`1c9c11eeac2414c1f9c386523edfcdcc5efbcf5a`（GitHub Actions `50607088969` 双环境通过）。
- **逐项核查**：
  1. `e123` `y=34.6` / `y=56.3` 实测仅在两处真实隔墙处断开 `[(33.41, 34.17), (68.22, 68.82)]`，`ヒ`/`ハ`/`ス`/`シ` 馆内横道全部连齐，四馆 5601 格 / 11202 半格 0 碰撞。
  2. `e7` 右下斜道支持 `axis: "diagonal"` 提取、线段投影吸附与双向反向平行线/箭头渲染（`diagonal` + `diagonal-reverse`）。
  3. M30 `map_regions` 事务无损迁移旧记录至 `day=1`，前后端与 IndexedDB 按天隔离、`day=0` 不串色；真 Chrome 375/1440 回归通过。
  4. `/api/booth-cells` 与 `/api/nav-graph` 改 `no-cache` 并附构建版本参数，根治发版后 1 小时旧缓存问题。
- **结论**：通过，随总评审单 `docs/reviews/phase-nav-regions-m41-review.md` 与 M41 合并为一单 PR 合入 `main`。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
