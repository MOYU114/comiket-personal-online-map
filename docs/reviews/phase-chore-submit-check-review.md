---
phase: phase-chore-submit-check
specs: []
branch: chore/submit-check
integration_branch: test/integration
scope: governance
reviewed_commit: 44bf78851cd4b3dbfd8db5c106b081c606356c7d
round: 1
status: APPROVED_TERMINATE
spec_partial: false
docs_exempt: 流程治理改动，规则已写入 AGENTS.md 4.6，无新模块、无接口、无依赖变化
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: claude
release_revision: ""
release_url: ""
updated_at: 2026-12-19T17:20:17+08:00
---

# 评审单：提审自检 check-submit、测试交给开发方和 CI

审核基线: 44bf78851cd4b3dbfd8db5c106b081c606356c7d（从 origin/main 942e994 切出）

## 1. 改动
1. `scripts/agent_guard.py` 新增两个子命令：
   - `run-tests`：按模块并行跑全量 unittest，外加前端 JS 语法检查和独立 node 测试；默认依次在 `with-pymupdf`、`without-pymupdf`（用 sitecustomize 屏蔽 fitz）两种环境跑，通过后按提交记到 `<git-common-dir>/agent_guard/test-runs.json`。工作区不干净时拒绝记账。
   - `check-submit <评审单>`：提审前自检。检查当前在 feat/fix/chore 分支、工作区干净、分支已推送且与远端一致；评审单 frontmatter 有 phase、scope、status、reviewed_commit、specs、tests_synced；reviewed_commit 在本分支上且之后没有代码改动；不是 test/integration 上的合并提交，历史里也没带进 test/integration 的合并；基于最新 origin/main；范围门禁（读 `~/comiket-dashboard/scopes.json`，与看板合入脚本同一套规则）；两种测试环境都有通过记录，或 GitHub CI 对该提交已绿（`gh run list`）。
2. `.github/workflows/ci-release.yml`：`verify` 改成 `with-pymupdf` / `without-pymupdf` 双矩阵，统一调用 `agent_guard.py run-tests --env current --no-record`，并设 `COMIKET_PERF_STRICT=1`；feat/fix/chore 分支推送即触发（原有触发保留）。
3. `tests/test_nav_mesh_routing.py`：速度基准的耗时断言只在 CI 上校验（与 `fix/perf-benchmark-ci-only` 同一改动，两单谁先合都不冲突）。
4. `tests/test_agent_guard.py`：新增 11 个 check-submit / run-tests 用例（正常通过、缺测试记录、未推送、工作区脏、frontmatter 不全、reviewed_commit 过期、不在分支上、test/integration 合并提交、落后 main、越界与 scope_exempt、run-tests 拒绝脏工作区）。
5. `tests/test_m11_pdf_export.py`：HTTP 等待上限 15s → 60s（审核会话发现负载 16 时全天 PDF 导出超时；这是等待上限，不是性能断言）。
6. `AGENTS.md` 4.5 分工表补 `governance` 一行；新增 4.6：提审前必须跑 check-submit；测试由开发方和 CI 负责，审核方只看 CI、读代码、实机抽查；计时断言只在 CI 校验。

看板（`~/comiket-dashboard`，不在仓库内，已直接上线）：待合入单之间如改到相同文件，标出“需在某单合入后同步 main”并生成同步提示；有 READY_FOR_REVIEW / FIXED_READY_FOR_REVERIFY 的评审单时顶部显示醒目横幅；合入脚本并行度限 4，失败模块串行重跑一次。

## 2. 测试
- `python3 scripts/agent_guard.py run-tests --jobs 4`（27ad559）：with-pymupdf 35 个模块全过（72s），without-pymupdf 35 个模块全过（97s），node 检查通过。
- `python3 -m unittest tests.test_agent_guard`：23 个用例全过。
- GitHub CI：以 chore/submit-check 推送后的 Actions 结果为准。

#### 合入说明（给 jing）
- **改了什么**：开发窗口提审前必须先跑一条自检命令，没推送、版本填错、没基于最新 main、越界、测试没过都会被当场拦下；GitHub 在装和不装 PDF 组件两种环境自动跑全量测试，审核只看 CI 结果；规则写进了 AGENTS.md 4.6。
- **为什么**：今天打回的大部分时间花在提审材料不齐和版本问题上，而且本机跑测试太慢、会随机超时。
- **影响范围**：门禁脚本、CI 配置、两个测试文件和 AGENTS.md，不影响应用功能和部署内容。
- **风险**：低。CI 变成两套环境，跑的时间会翻倍，但两套并行。
- **合入后要做的**：把通用提示词发给各开发窗口；各窗口 `git fetch origin` 后 rebase 到最新 main。

## 3. 审核记录
- 第 1 轮（27ad559）审核会话：无阻塞问题；建议补 4.5 分工表 governance 一行、放宽 PDF 测试等待时间。
- 44bf788 已按两条建议修改，等待复核（只需看 27ad559..44bf788 两个文件的差异）。


### Claude 审核（2026-12-19，基线 44bf788）
结论：通过。

- GitHub CI：27ad559 与 44bf788 的 push 运行均为 success，with-pymupdf / without-pymupdf 两套矩阵都跑完全量测试并通过。
- 本地抽查：tests.test_agent_guard 23 个用例通过；对本单运行 check-submit 通过。
- check-submit 能挡住：分支未推送、reviewed_commit 填 test/integration 合并提交（含历史带入）、未基于最新 origin/main、工作区不干净。
- CI 对 feat/**、fix/**、chore/** 推送触发；旧分支需 rebase 到本单合入后的 main 才会触发。
- AGENTS.md 4.6 与 4.5 不冲突；44bf788 补了 4.5 的 governance 行；PDF 测试仅放宽连接超时 15s→60s，不削弱功能校验。
- 非阻塞建议：run_node_checks 用 vm.Script 检查语法，将来引入 ES module 前端文件会误报；check-submit 优先读磁盘上的评审单，特性分支里留有旧副本时可能读错版本。

### 主管终审 · 2026-12-19 17:20（看板按钮）
jing 于 2026-12-19 17:20 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
