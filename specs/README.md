# Comiket Planner · Spec Coding 总索引与 Roadmap 看板

本项目所有新功能均遵循 **Spec-Driven Development**（参见根目录 [AGENTS.md](../AGENTS.md)）：每个模块在 `specs/<feature>/` 下独立维护 **需求文档（`requirements.md`）、详细设计（`design.md` + `design/`）、任务路线图（`roadmap.md`）、测试文档（`testing.md`）**，并与 `docs/reviews/` 的 Claude 独立审核联动留痕。

| 阶段 | 模块目录 | 分支 | 当前状态 | 评审文档 |
| :--- | :--- | :--- | :--- | :--- |
| **Phase 0** | [m0-governance](./m0-governance/) | `chore/m0-agent-governance` | 🟡 待评审 | [phase-0-review.md](../docs/reviews/phase-0-review.md) |
| **Phase 1** | [m1-mobile-ui](./m1-mobile-ui/) | `feat/m1-mobile-ui` | ⚪ 待开工 | `docs/reviews/phase-1-review.md` |
| **Phase 1** | [m2-vector-map](./m2-vector-map/) | `feat/m2-vector-map` | ⚪ 待开工 | `docs/reviews/phase-1-review.md` |
| **Phase 2** | [m3-android-offline](./m3-android-offline/) | `feat/m3-android-offline` | ⚪ 待开工 | `docs/reviews/phase-2-review.md` |
| **Phase 3** | [m4-gps-nav](./m4-gps-nav/) | `feat/m4-gps-nav` | ⚪ 待开工 | `docs/reviews/phase-3-review.md` |
| **Phase 4** | [m5-realtime-reroute](./m5-realtime-reroute/) | `feat/m5-realtime-reroute` | ⚪ 规划中（二期） | `docs/reviews/phase-4-review.md` |
| **M6** | [m6-google-auth-cloud-sync](./m6-google-auth-cloud-sync/) | `feat/m6-google-auth-cloud-sync` | 🔵 Batch 1 开发中 | `docs/reviews/phase-m6-review.md` |

## 跨模块架构与设计稿
- 总架构图与多端设计说明：[docs/design/architecture.md](../docs/design/architecture.md)
- 评审协作协议与记录索引：[docs/reviews/README.md](../docs/reviews/README.md)
