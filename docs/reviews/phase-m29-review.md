---
phase: phase-m29
specs:
  - specs/m29-path-edit-waypoints
branch: test/integration
reviewed_commit: cfe512e128464c997d7050c4c3e7980b08c9a4b4
scope: editor
scope_exempt: "backend/router.py, backend/exporter.py, backend/pdf_exporter.py, static/core/data_provider.js"
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: workbuddy
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T01:51:00+08:00
---

# M29 动线自由编辑与自定义途经点

特性分支 `feat/m29-path-edit-waypoints`，基于 deea372（含正式合入的 M26）。整单，独立于 M30。需求、设计、执行记录及用例见 [Spec](../../specs/m29-path-edit-waypoints/requirements.md) 和 [测试记录](../../specs/m29-path-edit-waypoints/testing.md)。

从第 2 站東1 カ-13a 到第 3 站カ-48a，拖动橙线从岛上方改走下方，只改变走法。旧 M20 的 waypoints 读作隐藏 controls；主动添加才产生 visits。恢复本段最短保留途经点；重排拆散有途经点的路段时拒绝并说明先移段或删除。新旧字段不混用。地图和清单以菱形区分，停留推移后续到达和结束时间。选点期间保持动线编辑状态，沿用 M30 双向入口保护，未改区域框选或染色。

越界说明：venue 的 backend/router.py 仅在最短规划候选累计距离已不可能改善时停止累加，非负距离与原 1 米改进判断不变，不改规则、路网及阈值；backend/exporter.py、backend/pdf_exporter.py 输出途经点文本和地图标注；offline 的 static/core/data_provider.js 仅同步离线 Markdown 导出。未新增依赖或接口。

## 验证记录

- `python3 scripts/agent_guard.py run-tests`：最终特性 cfe512e，安装/不安装 PyMuPDF 分别通过 45/45 个测试模块（23/22 秒）。本地含 M30 的集成 d32b7e4 分别通过 46/46 个模块（25/23 秒）。仅手工合并索引冲突，保留已有条目。
- [最终特性远端 CI](https://github.com/MOYU114/comiket-personal-online-map/actions/runs/50519528915)：verify (with-pymupdf) 和 verify (without-pymupdf) 均 success。前版 M13 40 摊最短规划超时，保留 500 ms 断言，优化后本地 `COMIKET_PERF_STRICT=1 python3 -m unittest tests.test_nav_mesh_routing.TestM13NavMeshRouting.test_tc_m13_08_performance_benchmark` 通过。
- `python3 -m unittest tests.test_m29_waypoints`：5 项通过；覆盖三图、同图跨厅、跨图跨日拒绝、锁定、冲突、旧版兼容配合 M20、停留与 Python/离线 SQLite 一致性。
- `NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m29_browser.js`：本地真实应用临时账号，两个视口各连续拖动 10 次；无新增标记或站点，撤销重做、选点、排序、恢复最短、保存重开、点按及拖动标记、编辑备注与停留、移段、删除后取消通过。手机为 Chrome 视口模拟，不代表真机测试。

#### 功能截图

| 操作 | 手机 375px | 桌面 1440px |
| --- | --- | --- |
| 调整走法：橙线改走カ区下方，不新增标记 | ![手机调整走法](screenshots/phase-m29/mobile-375-drag.png) | ![桌面调整走法](screenshots/phase-m29/desktop-1440-drag.png) |
| 添加途经点：选择插入站对并填写备注 | ![手机添加](screenshots/phase-m29/mobile-375-form.png) | ![桌面添加](screenshots/phase-m29/desktop-1440-form.png) |
| 两个途经点的备注、停留与顺序 | ![手机清单](screenshots/phase-m29/mobile-375-list.png) | ![桌面清单](screenshots/phase-m29/desktop-1440-list.png) |
| 确认生效后重新加载、打开编辑器 | ![手机重开](screenshots/phase-m29/mobile-375-reopen.png) | ![桌面重开](screenshots/phase-m29/desktop-1440-reopen.png) |
