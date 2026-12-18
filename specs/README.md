# Comiket Planner · Spec Coding 总索引与 Roadmap 看板

本项目所有新功能均遵循 **Spec-Driven Development**（参见根目录 [AGENTS.md](../AGENTS.md)）：每个模块在 `specs/<feature>/` 下独立维护 **需求文档（`requirements.md`）、详细设计（`design.md` + `design/`）、任务路线图（`roadmap.md`）、测试文档（`testing.md`）**，并与 `docs/reviews/` 的 Claude 独立审核联动留痕。

> **归档约定**：凡已通过评审并正式合入 `main` 的功能 Spec，统一迁入 `specs/archive/<feature>/`，保持 `specs/` 根目录聚焦当前活跃开发任务。`scripts/agent_guard.py check-spec` 同时兼容 `specs/<feature>` 与 `specs/archive/<feature>`。

## 进行中 / 待评审合入 `main`（`specs/`）

| 阶段 | 模块目录 | 分支 | 当前状态 | 评审文档 |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 2** | [m3-android-offline](./m3-android-offline/) | `feat/m3-android-offline` | 🟡 已合入 `test/integration` 待评审 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [m4-gps-nav](./m4-gps-nav/) | `feat/m4-gps-nav` | 🟡 已合入 `test/integration` 待评审 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [m5-realtime-reroute](./m5-realtime-reroute/) | `feat/m5-realtime-reroute` | 🟡 已合入 `test/integration` 待评审 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [m8-official-booth-cells](./m8-official-booth-cells/) | `feat/m8-official-booth-cells` | 🟡 已合入 `test/integration` 待评审 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **Phase 2** | [m9-route-style-playback](./m9-route-style-playback/) | `feat/m9-route-style-playback` | 🟡 已合入 `test/integration` 待评审 | [phase-2-review.md](../docs/reviews/phase-2-review.md) |
| **M13** | [m13-corridor-nav-mesh](./m13-corridor-nav-mesh/) | `feat/m13-corridor-nav-mesh` | 📋 Spec 定稿，待实现 | `docs/reviews/phase-m13-review.md` |

## 已合入 `main` 归档（`specs/archive/`）

| 阶段 | 归档目录 | 合并基线 / 线上版本 | 状态 | 评审文档 |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0** | [archive/m0-governance](./archive/m0-governance/) | 已合入 `main` | ✅ 已归档 | [phase-0-review.md](../docs/reviews/phase-0-review.md) |
| **Phase 1** | [archive/m1-mobile-ui](./archive/m1-mobile-ui/) | 已合入 `main`（`cmk-4cac2839-00008-cbm`） | ✅ 已归档 | [phase-1-review.md](../docs/reviews/phase-1-review.md) |
| **Phase 1** | [archive/m2-vector-map](./archive/m2-vector-map/) | 已合入 `main`（`cmk-4cac2839-00008-cbm`） | ✅ 已归档 | [phase-1-review.md](../docs/reviews/phase-1-review.md) |
| **M6** | [archive/m6-google-auth-cloud-sync](./archive/m6-google-auth-cloud-sync/) | 已合入 `main`（`cmk-4cac2839-00009-m75`） | ✅ 已归档 | [phase-m6-review.md](../docs/reviews/phase-m6-review.md) |

## 跨模块架构与设计稿
- 总架构图与多端设计说明：[docs/design/architecture.md](../docs/design/architecture.md)
- 评审协作协议与记录索引：[docs/reviews/README.md](../docs/reviews/README.md)
