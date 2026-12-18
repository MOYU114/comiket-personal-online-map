# M0 · 研发治理、Spec Coding 规范与跨 Agent 评审门禁 — 需求文档

## 1. 背景与目标
为确保多人/多 Agent（Antigravity Swarm + Claude Reviewer + Release Agent）在多端演进期间代码质量可控、历史可追溯、主干分支绝不被污染，需要建立一套可复用的工程治理底座。

## 2. 核心需求
1. **全局共识文档（`AGENTS.md`）**：固化完整端到端研发流程图（需求 → Spec Coding → 特性分支/Swarm 并行 → `test/integration` 测试同步 → Claude 评审闭环 → 门禁校验 → 主管终审 → 合入 `main` → 自动发布 Agent → Claude 通知主管）。
2. **Git 分支硬约束**：严禁直接提交/强推 `main` 或 `master`；一需求一特性分支；所有集成测试统一在 `test/integration` 进行。
3. **Spec Coding 分目录留痕**：每个功能在 `specs/<feature>/` 下独立维护 `requirements.md`、`design.md`（+ `design/` 设计稿）、`roadmap.md`、`testing.md`。
4. **可执行门禁脚本（`scripts/agent_guard.py`）**：
   - 分支保护检查（`check-branch`）与本地 Git 钩子安装（`install-hooks`）；
   - 隐私红线检查（`check-privacy`）；
   - Spec 四件套完整性校验（`check-spec`）；
   - Claude 终审文档校验（`check-review`）：**只比对 `docs/reviews/` 之外的代码/配置/Spec 差异**，避免审核意见提交本身改变 HEAD 导致死锁；
   - 主干合并总门禁（`check-merge`）：联动主管签发与全量单元测试。
5. **CI 基础流水线**：新增 `.github/workflows/ci-release.yml` 自动运行隐私门禁、Spec 校验、后端单测与前端 JS 语法检查。

## 3. 验收标准
- `AGENTS.md` 包含完整可复用流程图与协议约定；
- `scripts/agent_guard.py` 全部子命令具备独立单元测试且 100% 通过；
- M0–M5 全部 Spec 目录四件套已建立并可通过 `check-spec`；
- 本地测试分支 `test/integration` 与 `chore/m0-agent-governance` 已建立，未对 `main` 做任何直接提交。
