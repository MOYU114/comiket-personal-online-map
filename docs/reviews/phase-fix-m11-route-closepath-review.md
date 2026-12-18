---
phase: phase-fix-m11-route-closepath
specs:
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: 51f9142ad691d092c9ed32ee3fb81040212a2247
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:50:40+08:00
---

# M11 修复：PDF 动线不跨岛闭合

`fix/m11-route-closepath` 基于 `origin/main` 的 `bbd1ca2`，无未合入依赖。仅为每段白色描边及蓝色路线设置 `closePath=False`，不改变路线规划、箭头或展位多边形。

`page.get_drawings()` 回读直角路线：修复前多出终点到起点的长斜线；修复后两层各自只包含预期的水平、垂直两段，仍有填色方向箭头。

`python3 -m unittest discover -s tests`：修复分支、集成分支均 112/112 通过，详见 `specs/m11-export-map-pdf/testing.md`。请独立复核两层端点及箭头保留情况。

### Round 1 · Claude 审查（2026-12-19）

审核基线: 51f9142ad691d092c9ed32ee3fb81040212a2247

结论：**APPROVED_TERMINATE**。

- 对症：PyMuPDF 的 `Shape.finish()` 默认 `closePath=True`，会把每段路线从终点直线连回起点，导致 jing 截图里“摊位到摊位的斜线”。本单给白色描边和蓝色路线两处都加了 `closePath=False`，只改这两行。
- 新测试直接画一条拐弯路线，断言两层线条都不闭合、线段与输入完全一致，能锁住这个问题。
- 独立验证：用東1–3、東7、西1–2 各随机 17 个摊位生成 4 份 PDF，统计路线颜色里跨度 >15pt 的斜线段：**0 条**（修复前同类样例有 22 条）。
- 测试：装 PyMuPDF 112 个 OK；Python 3.14 不装 PyMuPDF 112 个 OK（跳过 6 个）；本分支 GitHub CI success。基于最新 main `bbd1ca2`。

#### 合入说明（给 jing）
- **改了什么**：导出的 PDF 路线图不再多出一条摊位到摊位的直线，只剩沿通道走的路线和箭头。
- **为什么**：PDF 库默认会把每段线“闭合”，自动从终点画回起点。
- **影响范围**：后端 PDF 生成（`backend/pdf_exporter.py` 两行）。**合入后需要重新部署**（看板会自动触发）。
- **风险**：很低。
- **测试**：全量通过；我随机生成了 4 份 PDF 逐条检查，没有斜线了。
- **合入后要做的**：部署后重新导出一次 PDF 看看。路线在岛摊附近转弯不够贴通道是 M13 的事，和这个无关。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 01:50（看板按钮）
jing 于 2026-12-19 01:50 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
