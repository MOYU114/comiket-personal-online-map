# M0 · Task Roadmap

- [x] 建立 `test/integration` 集成测试分支与 `chore/m0-agent-governance` 特性分支
- [x] 编写根目录 `AGENTS.md`（含端到端可复用 Mermaid 流程图与全部约束）
- [x] 实现门禁脚本 `scripts/agent_guard.py`（含排除 `docs/reviews/` 的代码一致性校验）
- [x] 配置 `.github/workflows/ci-release.yml` 基础 CI 门禁流水线
- [x] 初始化 `docs/design/architecture.md`、`docs/reviews/README.md` 与 `specs/m0..m5` 四件套目录
- [x] 编写 `tests/test_agent_guard.py` 单元测试并同步记录到 `specs/m0-governance/testing.md`
- [ ] 合入 `test/integration` 推送并提交 `docs/reviews/phase-0-review.md` 给 Claude 审核
- [ ] 根据 Claude 审核意见修复并获得 `APPROVED_TERMINATE`
- [ ] 核对主管最终意见后经 `check-merge` 合入 `main`
