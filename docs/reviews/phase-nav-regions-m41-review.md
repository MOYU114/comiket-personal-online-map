---
phase: phase-nav-regions-m41
specs:
  - specs/fix-nav-daily-regions
  - specs/m41-pdf-export-layers
branch: test/integration
scope: venue, editor, offline
scope_exempt: "backend/db.py backend/regions.py backend/server.py backend/pdf_exporter.py static/app.js static/index.html static/styles.css static/core/pwa_startup.js static/core/region_editor.js static/core/region_store.js"
reviewed_commit: 0d877fe654d9096ae58f638795f9c7bf0472a90e
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-20T17:31:06+08:00
screenshots_exempt: 两项已独立审核通过的功能零冲突合并，双环境单测与两套真 Chrome 375px/1440px 回归均实跑通过
---

# 联合评审单：路网馆界/東7斜道 + M30 染色按天隔离 + 旧缓存修复 + M41 导出 PDF 图层选项

#### 合入说明

将两项已独立完成审核的改动零冲突合并为单一 PR 一次性合入 `main`：
1. **路网缺口与東7斜道修复**：补齐 `e123` `y=34.6`/`56.3` 紧邻两处隔墙两侧（`ヒ`/`ハ`/`ス`/`シ`）的馆内横道并保留真实隔墙；恢复 `e7` 右下斜道泳道提取、投影吸附及双向反向平行箭头渲染。
2. **M30 区域染色按天隔离**：`map_regions` 主键迁为 `(user_id, event_code, day, map_id, id)`，启动事务自动将线上旧记录无损迁至 `day=1`；前后端与 IndexedDB 按天读写隔离，`day=0` 不叠色。
3. **格表与路网防旧缓存**：`/api/booth-cells` 与 `/api/nav-graph` 改为 `no-cache`，前端请求附带构建版本号，避免发版后 1 小时吃到旧数据。
4. **M41 导出路线图 PDF 图层选项**：导出弹窗新增 5 项图层开关（摊位格、自定义颜色分区、动线、未选、文字标签），默认同步主界面地图工具栏状态并支持记住本机偏好；后端支持四馆（含南1・2）矢量导出与按天隔离的自定义分区渲染及图例。

## 独立审核与联合验证结论（Gemini）

- **合并基线**：`0d877fe654d9096ae58f638795f9c7bf0472a90e`（分支 `feat/nav-regions-m41-bundle`，合并 `1c9c11e` + `6397d20`，0 合并冲突）
- **GitHub Actions 双环境 CI**：Run `50607699049` 双环境通过（原单分支 CI `50607088969` 与 `50606650242` 均已通过）
- **本机验证**：
  - `with-pymupdf` 56/56 模块通过（33s）、`without-pymupdf` 56/56 模块通过（20s）
  - 跨功能端到端校验：M41 PDF 导出勾选 `show_regions=True` 时，第 1 日仅输出第 1 日分区、第 2 日仅输出第 2 日分区，零跨日串色
  - 真 Chrome 375px + 1440px：`tests/m41_pdf_export_browser.js` 与 `tests/m30_preview.py` 全部通过
  - `check-privacy` 与两个 Spec 目录 `check-spec` 全部通过
- **结论**：全部通过，准予通过看板脚本开单一 PR 合入 `main`。

### 主管终审 · 走 GitHub PR（2026-12-20 17:31 开单）
合入脚本把本单做成 PR（分支 `merge/phase-nav-regions-m41`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
