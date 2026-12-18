---
phase: phase-fix-m11-route-closepath
specs:
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: 51f9142ad691d092c9ed32ee3fb81040212a2247
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:41:00+08:00
---

# M11 修复：PDF 动线不跨岛闭合

`fix/m11-route-closepath` 基于 `origin/main` 的 `bbd1ca2`，无未合入依赖。仅为每段白色描边及蓝色路线设置 `closePath=False`，不改变路线规划、箭头或展位多边形。

`page.get_drawings()` 回读直角路线：修复前多出终点到起点的长斜线；修复后两层各自只包含预期的水平、垂直两段，仍有填色方向箭头。

`python3 -m unittest discover -s tests`：修复分支、集成分支均 112/112 通过，详见 `specs/m11-export-map-pdf/testing.md`。请独立复核两层端点及箭头保留情况。
