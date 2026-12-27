# Comiket Planner · Spec Coding 总索引与 Roadmap 看板

本项目所有新功能均遵循 **Spec-Driven Development**（参见根目录 [AGENTS.md](../AGENTS.md)）：每个模块在 `specs/<feature>/` 下独立维护 **需求文档（`requirements.md`）、详细设计（`design.md` + `design/`）、任务路线图（`roadmap.md`）、测试文档（`testing.md`）**，并与 `docs/reviews/` 的 Claude 独立审核联动留痕。

> **归档约定**：凡已通过评审并正式合入 `main` 的功能 Spec，统一迁入 `specs/archive/<feature>/`，保持 `specs/` 根目录聚焦当前活跃开发任务。`scripts/agent_guard.py check-spec` 同时兼容 `specs/<feature>` 与 `specs/archive/<feature>`。

## 进行中 / 待评审合入 `main`（`specs/`）

| 阶段 | 模块目录 | 分支 | 当前状态 | 评审文档 |
| :--- | :--- | :--- | :--- | :--- |
| **M18** | [m18-manual-paste-import](./m18-manual-paste-import/) | `feat/m18-manual-paste-import` | 📋 Spec 定稿，待实现（**第 1 个做**：解析规则 + 粘贴识别，手动导入主入口） | `docs/reviews/phase-m18-review.md` |
| **M21** | [m21-booth-selector](./m21-booth-selector/requirements.md) | `feat/m21-booth-selector` | 二级展位选择、切日定位、查重与整单回填（[#2](https://github.com/MOYU114/comiket-personal-online-map/issues/2)） | `docs/reviews/phase-m21-review.md` |
| **M17** | [m17-ios-pwa-offline](./m17-ios-pwa-offline/) | `feat/m17-ios-pwa-offline` | 🧪 Phase 1（iOS PWA 离线增强）已实现待审；Phase 2 TestFlight 不做（`spec_partial: true`） | `docs/reviews/phase-m17-p1-review.md` |
| **M20** | [m20-route-editor](./m20-route-editor/requirements.md) | `feat/m20-route-editor` | 第 1～2 期 · 草稿、有向锁链、全局靠侧、三策略与多选分组；第 3～4 期待续 | `docs/reviews/phase-m20-p1-p2-review.md` |
| **Hotfix #1** | [fix-hall-entrances](./fix-hall-entrances/requirements.md) | `fix/hall-entrances` | 分馆入口、首摊路线和馆内自选起点（[Issue #1](https://github.com/MOYU114/comiket-personal-online-map/issues/1)） | `docs/reviews/phase-fix-hall-entrances-review.md` |
| **M23** | [m23-ab-half-cells](./m23-ab-half-cells/requirements.md) | `feat/m23-ab-half-cells` | scope: venue · 修正岛摊 a/b 半格逆时针划分方向（三图全量重算、四消费方同步、截图岛回归） | `docs/reviews/phase-m23-review.md` |

- [M28 浏览器启动可靠性](m28-pwa-startup-reliability/requirements.md) · offline · P0

## 已合入 `main` 归档（`specs/archive/`）

| 阶段 | 归档目录 | 合并基线 / 线上版本 | 状态 | 评审文档 |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0** | [archive/m0-governance](./archive/m0-governance/) | 已合入 `main` | ✅ 已归档 | [phase-0-review.md](../docs/reviews/phase-0-review.md) |
| **Phase 1** | [archive/m1-mobile-ui](./archive/m1-mobile-ui/) | 已合入 `main`（`<service>-00008-cbm`） | ✅ 已归档 | [phase-1-review.md](../docs/reviews/phase-1-review.md) |
| **Phase 1** | [archive/m2-vector-map](./archive/m2-vector-map/) | 已合入 `main`（`<service>-00008-cbm`） | ✅ 已归档 | [phase-1-review.md](../docs/reviews/phase-1-review.md) |
| **M6** | [archive/m6-google-auth-cloud-sync](./archive/m6-google-auth-cloud-sync/) | 已合入 `main`（`<service>-00009-m75`） | ✅ 已归档 | [phase-m6-review.md](../docs/reviews/phase-m6-review.md) |
| **Phase 2** | [archive/m3-android-offline](./archive/m3-android-offline/) | 已合入 `main`（`<service>-00013-k4w`） | ✅ 已归档 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [archive/m4-gps-nav](./archive/m4-gps-nav/) | 已合入 `main`（`<service>-00013-k4w`） | ✅ 已归档 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [archive/m5-realtime-reroute](./archive/m5-realtime-reroute/) | 已合入 `main`（`<service>-00013-k4w`） | ✅ 已归档 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [archive/m8-official-booth-cells](./archive/m8-official-booth-cells/) | 已合入 `main`（`<service>-00013-k4w`） | ✅ 已归档 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [archive/m9-route-style-playback](./archive/m9-route-style-playback/) | 已合入 `main`（`<service>-00013-k4w`） | ✅ 已归档 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Docs** | [archive/docs-readme-user-guide](./archive/docs-readme-user-guide/) | 已合入 `main`（`cb016e1`） | ✅ 已归档 | [phase-docs-readme-review.md](../docs/reviews/phase-docs-readme-review.md) |
| **Hotfix** | [archive/fix-search-autofill](./archive/fix-search-autofill/) | 已合入 `main`（`7eba697`） | ✅ 已归档 | [phase-fix-search-autofill-review.md](../docs/reviews/phase-fix-search-autofill-review.md) |
| **M12** | [archive/m12-catalog-cell-highlight](./archive/m12-catalog-cell-highlight/) | 已合入 `main`（`2a67b81`） | ✅ 已归档 | [phase-m12-review.md](../docs/reviews/phase-m12-review.md) |
| **M10** | [archive/m10-ai-research-skill-import](./archive/m10-ai-research-skill-import/) | 已合入 `main`（`5a44151`） | ✅ 已归档 | [phase-m10-review.md](../docs/reviews/phase-m10-review.md) |
| **Hotfix** | [archive/fix-ci-android-sdk](./archive/fix-ci-android-sdk/) | 已合入 `main`（`deb7905`） | ✅ 已归档 | [phase-fix-ci-android-sdk-review.md](../docs/reviews/phase-fix-ci-android-sdk-review.md) |
| **M11** | [archive/m11-export-map-pdf](./archive/m11-export-map-pdf/) | 已合入 `main`（`d32a368` / `fd11e0b`） | ✅ 已归档 | [phase-m11-review.md](../docs/reviews/phase-m11-review.md) / [phase-fix-m11-route-closepath-review.md](../docs/reviews/phase-fix-m11-route-closepath-review.md) |
| **Hotfix** | [archive/fix-x-parse-booth](./archive/fix-x-parse-booth/) | 已合入 `main`（`ab0bcee`） | ✅ 已归档 | [phase-fix-x-parse-booth-review.md](../docs/reviews/phase-fix-x-parse-booth-review.md) |
| **M14** | [archive/m14-circle-csv-import](./archive/m14-circle-csv-import/) | 已合入 `main`（`3176332`） | ✅ 已归档（合入时自动） | [phase-m14-review.md](../docs/reviews/phase-m14-review.md) |
| **M13** | [archive/m13-corridor-nav-mesh](./archive/m13-corridor-nav-mesh/) | 已合入 `main`（`5f67d4f`） | ✅ 已归档（合入时自动） | [phase-m13-review.md](../docs/reviews/phase-m13-review.md) |
| **M16** | [archive/m16-heat-weight-settings](./archive/m16-heat-weight-settings/) | 已合入 `main`（`5a5f806`） | ✅ 已归档（合入时自动） | [phase-m16-review.md](../docs/reviews/phase-m16-review.md) |
| **M15** | [archive/m15-map-first-editing](./archive/m15-map-first-editing/) | 已合入 `main`（`6432938`） | ✅ 已归档（合入时自动） | [phase-m15-review.md](../docs/reviews/phase-m15-review.md) |
| **M19** | [archive/m19-skill-following-batch](./archive/m19-skill-following-batch/) | 已合入 `main`（`fe90dff`） | ✅ 已归档（合入时自动） | [phase-m19-review.md](../docs/reviews/phase-m19-review.md) |
| **Hotfix #3** | [archive/fix-planner-dialog](./archive/fix-planner-dialog/) | 已合入 `main`（`d0a5f47`） | ✅ 已归档（合入时自动） | [phase-fix-planner-dialog-review.md](../docs/reviews/phase-fix-planner-dialog-review.md) |
| **—** | [archive/m21-booth-selector](./archive/m21-booth-selector/) | 已合入 `main`（`3501686`） | ✅ 已归档（合入时自动） | [phase-m21-review.md](../docs/reviews/phase-m21-review.md) |
| **—** | [archive/fix-hall-entrances](./archive/fix-hall-entrances/) | 已合入 `main`（`14468a6`） | ✅ 已归档（合入时自动） | [phase-fix-hall-entrances-review.md](../docs/reviews/phase-fix-hall-entrances-review.md) |
| **—** | [archive/m23-ab-half-cells](./archive/m23-ab-half-cells/) | 已合入 `main`（`8fdca45`） | ✅ 已归档（合入时自动） | [phase-m23-review.md](../docs/reviews/phase-m23-review.md) |
| **Venue 后续** | [archive/venue-followups](./archive/venue-followups/) | 已合入 `main`（`b81de46`） | ✅ 已归档（合入时自动） | [phase-venue-followups-review.md](../docs/reviews/phase-venue-followups-review.md) |
| **M22** | [archive/m22-list-merge-order](./archive/m22-list-merge-order/) | 已合入 `main`（`8674861`） | ✅ 已归档（合入时自动） | [phase-m22-review.md](../docs/reviews/phase-m22-review.md) |
| **M24** | [archive/m24-hall-fold](./archive/m24-hall-fold/) | 已合入 `main`（`2f7997f`） | ✅ 已归档（合入时自动） | [phase-m24-review.md](../docs/reviews/phase-m24-review.md) |
| **—** | [archive/fix-p0-session-restore](./archive/fix-p0-session-restore/) | 已合入 `main`（`dae6932`） | ✅ 已归档（合入时自动） | [phase-fix-p0-session-restore-review.md](../docs/reviews/phase-fix-p0-session-restore-review.md) |
| **—** | [archive/m25-catalog-paste](./archive/m25-catalog-paste/) | 已合入 `main`（`72ab687`） | ✅ 已归档（合入时自动） | [phase-m25-review.md](../docs/reviews/phase-m25-review.md) |
| **M27** | [archive/m27-desktop-gate-fold](./archive/m27-desktop-gate-fold/) | 已合入 `main`（`76802a9`） | ✅ 已归档（合入时自动） | [phase-m27-review.md](../docs/reviews/phase-m27-review.md) |
| **Fix M27** | [archive/fix-m27-mobile-panel](./archive/fix-m27-mobile-panel/) | 已合入 `main`（`411e28b`） | ✅ 已归档（合入时自动） | [phase-fix-m27-mobile-panel-review.md](../docs/reviews/phase-fix-m27-mobile-panel-review.md) |
| **—** | [archive/m26-lane-snap-fix](./archive/m26-lane-snap-fix/) | 已合入 `main`（`fb00de6`） | ✅ 已归档（合入时自动） | [phase-m26-review.md](../docs/reviews/phase-m26-review.md) |
| **—** | [archive/m28-pwa-startup-reliability](./archive/m28-pwa-startup-reliability/) | 已合入 `main`（`1d634ad`） | ✅ 已归档（合入时自动） | [phase-m28-review.md](../docs/reviews/phase-m28-review.md) |
| **M29** | [archive/m29-path-edit-waypoints](./archive/m29-path-edit-waypoints/) | 已合入 `main`（`d39c384`） | ✅ 已归档（合入时自动） | [phase-m29-review.md](../docs/reviews/phase-m29-review.md) |
| **M30** | [archive/m30-booth-region-annotation](./archive/m30-booth-region-annotation/) | 已合入 `main`（`5a385d2`） | ✅ 已归档（合入时自动） | [phase-m30-review.md](../docs/reviews/phase-m30-review.md) |
| **Sheets** | [archive/fix-sheets-personal-only](./archive/fix-sheets-personal-only/) | 已合入 `main`（`170b3d2`） | ✅ 已归档（合入时自动） | [phase-sheets-personal-only-review.md](../docs/reviews/phase-sheets-personal-only-review.md) |
| **M35** | [archive/m35-day-itinerary](./archive/m35-day-itinerary/) | 已合入 `main`（`9a0ff81`） | ✅ 已归档（走 PR 后补归档） | [phase-m35-review.md](../docs/reviews/phase-m35-review.md) |
| **M31** | [archive/m31-field-startup](./archive/m31-field-startup/) | 已合入 `main`（`a2fa5ff`） | ✅ 已归档（合入时自动） | [phase-m31-review.md](../docs/reviews/phase-m31-review.md) |
| **M32** | [archive/m32-hall-registry](./archive/m32-hall-registry/) | 已合入 `main`（`45df94d`） | ✅ 已归档（合入时自动） | [phase-m32-review.md](../docs/reviews/phase-m32-review.md) |
| **M30 修复** | [archive/m30-region-fixes](./archive/m30-region-fixes/) | 已合入 `main`（`77161e9`） | ✅ 已归档（合入时自动） | [phase-m30-region-fixes-review.md](../docs/reviews/phase-m30-region-fixes-review.md) |
| **M39** | [archive/m39-remove-venue-doors](./archive/m39-remove-venue-doors/) | 已合入 `main`（`c6d360d`） | ✅ 已归档（合入时自动） | [phase-m39-m37-m34-review.md](../docs/reviews/phase-m39-m37-m34-review.md) |
| **M37** | [archive/m37-user-route-first](./archive/m37-user-route-first/) | 已合入 `main`（`c6d360d`） | ✅ 已归档（合入时自动） | [phase-m39-m37-m34-review.md](../docs/reviews/phase-m39-m37-m34-review.md) |
| **M34** | [archive/m34-route-endpoints](./archive/m34-route-endpoints/) | 已合入 `main`（`c6d360d`） | ✅ 已归档（合入时自动） | [phase-m39-m37-m34-review.md](../docs/reviews/phase-m39-m37-m34-review.md) |
| **M40** | [archive/m40-panel-resizer](./archive/m40-panel-resizer/) | 已合入 `main`（`e6cfb5e`） | ✅ 已归档（合入时自动） | [phase-c109-final-review.md](../docs/reviews/phase-c109-final-review.md) |
| **M36** | [archive/m36-offline-drafts](./archive/m36-offline-drafts/) | 已合入 `main`（`e6cfb5e`） | ✅ 已归档（合入时自动） | [phase-c109-final-review.md](../docs/reviews/phase-c109-final-review.md) |
| **M33** | [archive/m33-lane-graph](./archive/m33-lane-graph/) | 已合入 `main`（`e6cfb5e`） | ✅ 已归档（合入时自动） | [phase-c109-final-review.md](../docs/reviews/phase-c109-final-review.md) |
| **M38** | [archive/m38-router-perf](./archive/m38-router-perf/) | 已合入 `main`（`e6cfb5e`） | ✅ 已归档（合入时自动） | [phase-c109-final-review.md](../docs/reviews/phase-c109-final-review.md) |
| **Bugfix** | [archive/fix-nav-daily-regions](./archive/fix-nav-daily-regions/) | 已合入 `main`（`915b7b0`） | ✅ 已归档（合入时自动） | [phase-nav-regions-m41-review.md](../docs/reviews/phase-nav-regions-m41-review.md) |
| **M41** | [archive/m41-pdf-export-layers](./archive/m41-pdf-export-layers/) | 已合入 `main`（`915b7b0`） | ✅ 已归档（合入时自动） | [phase-nav-regions-m41-review.md](../docs/reviews/phase-nav-regions-m41-review.md) |
| **—** | [archive/fix-e123-open-aisles](./archive/fix-e123-open-aisles/) | 已合入 `main`（`1478a16`） | ✅ 已归档（合入时自动） | [phase-fix-e123-open-aisles-review.md](../docs/reviews/phase-fix-e123-open-aisles-review.md) |
| **—** | [archive/m42-viewport-sync-layout](./archive/m42-viewport-sync-layout/) | 已合入 `main`（`61345cf`） | ✅ 已归档（合入时自动） | [phase-m42-review.md](../docs/reviews/phase-m42-review.md) |
| **—** | [archive/v1.0.0-release-docs](./archive/v1.0.0-release-docs/) | 已合入 `main`（`c8c6840`） | ✅ 已归档（合入时自动） | [phase-v1-0-0-docs-review.md](../docs/reviews/phase-v1-0-0-docs-review.md) |
| **—** | [archive/fix-android-offline-sync](./archive/fix-android-offline-sync/) | 已合入 `main`（`353cfec`） | ✅ 已归档（合入时自动） | [phase-fix-android-offline-sync-review.md](../docs/reviews/phase-fix-android-offline-sync-review.md) |

## 跨模块架构与设计稿
- 产品宪章（原则与已定决策）：[docs/constitution.md](../docs/constitution.md)
- 总架构图与多端设计说明：[docs/architecture/](../docs/architecture/README.md)
- 评审协作协议与记录索引：[docs/reviews/README.md](../docs/reviews/README.md)

- [M26 岛间过道与吸附修复](m26-lane-snap-fix/requirements.md) · editor
- [M42 桌面齐屏三区布局与地图/清单双向联动](m42-viewport-sync-layout/requirements.md) · desktop layout · checklist/map sync
