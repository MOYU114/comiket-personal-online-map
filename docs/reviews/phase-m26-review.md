---
phase: phase-m26
scope: editor
scope_exempt:
  - scripts/build_nav_graph.py
  - data/nav_graph_C109.json
  - data/booth_cells_C109.json
  - backend/router.py
  - static/core/router.js
  - scripts/export_golden_vectors.py
  - tests/fixtures/golden_vectors.json
  - tests/test_hall_api.py
  - tests/test_hall_routing.py
specs:
  - specs/m26-lane-snap-fix
branch: test/integration
reviewed_commit: ee4bb8a932d39d0a2a9c7bbc871af78e64e83c89
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: workbuddy
release_revision: ""
release_url: ""
updated_at: 2026-12-19T23:26:11+08:00
---
# M26 岛间泳道和第 14 站吸附

ハ/ノ 灰格由编辑器绘制，不是官方摊位或障碍。去掉灰格，补齐局部过道，避免相近泳道合并偏移。保留墙、设施与 Liang–Barsky 校验。

范围说明：venue 的建图脚本、格表、路网及 Python/JS 路由须共同定位接入点；分馆与离线 golden 的生成器、样本和断言同步实测距离，未修改通行规则。特性与集成均通过双环境 run-tests。详见 [距离对比与测试](../../specs/m26-lane-snap-fix/testing.md)。

#### 功能截图

mobile-375：第 13 至 14 站沿ハ与ノ岛间直行。

![mobile-375 第 13 至 14 站沿ハ与ノ岛间直行](screenshots/phase-m26/mobile-375-aisle.png)

mobile-375：拖动途经点至中间泳道 x=36.95。

![mobile-375 拖动途经点至中间泳道 x=36.95](screenshots/phase-m26/mobile-375-drag.png)

mobile-375：第 14 站在ハ-08a 正面过道，半格 y=53.34。

![mobile-375 第 14 站在ハ-08a 正面过道，半格 y=53.34](screenshots/phase-m26/mobile-375-stop14.png)

desktop-1440：第 13 至 14 站沿ハ与ノ岛间直行。

![desktop-1440 第 13 至 14 站沿ハ与ノ岛间直行](screenshots/phase-m26/desktop-1440-aisle.png)

desktop-1440：拖动途经点至中间泳道 x=36.95。

![desktop-1440 拖动途经点至中间泳道 x=36.95](screenshots/phase-m26/desktop-1440-drag.png)

desktop-1440：第 14 站在ハ-08a 正面过道，半格 y=53.34。

![desktop-1440 第 14 站在ハ-08a 正面过道，半格 y=53.34](screenshots/phase-m26/desktop-1440-stop14.png)
