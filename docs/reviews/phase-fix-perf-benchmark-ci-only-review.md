---
phase: phase-fix-perf-benchmark-ci-only
specs: []
branch: fix/perf-benchmark-ci-only
integration_branch: test/integration
scope: governance
reviewed_commit: 17ac67a8f22bca286f340ecc13f0d1be07174d40
round: 1
status: APPROVED_TERMINATE
spec_partial: false
docs_exempt: 只改测试文件中的计时断言条件，无新模块、无接口、无依赖变化
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: claude
release_revision: ""
release_url: ""
updated_at: 2026-12-19T17:23:05+08:00
---

# 评审单：路线规划速度基准只在 CI 上校验耗时

审核基线: 17ac67a8f22bca286f340ecc13f0d1be07174d40（从 origin/main 942e994 切出）

## 1. 改动
- 只改 `tests/test_nav_mesh_routing.py` 的 `test_tc_m13_08_performance_benchmark`：两条耗时断言（单次寻路 < 15ms、40 摊位规划 < 500ms）只在环境变量 `CI` 或 `COMIKET_PERF_STRICT` 存在时校验；功能断言（40 步、smart 模式 40 步）照常在本机执行。
- 原因：这台 Mac 负载常年 10～15，看板合入门禁在本机跑全量时该项实测 527～763ms，随机拦下 M17 合入。GitHub Actions 自动设置 `CI=true`，耗时回归仍由 CI 把关。

## 2. 测试
- 本机：`python3 -m unittest -k performance_benchmark tests.test_nav_mesh_routing` → OK（不校验耗时）。
- 本机：`CI=1 python3 -m unittest -k performance_benchmark tests.test_nav_mesh_routing` → 按预期仍会因本机负载超时失败，说明 CI 下断言仍生效。
- GitHub CI：推送 `fix/perf-benchmark-ci-only` 后的运行结果以 Actions 为准。

#### 合入说明（给 jing）
- **改了什么**：路线规划速度测试在你电脑上不再检查耗时，只检查算出的路线对不对；耗时仍由 GitHub CI 检查。
- **为什么**：电脑忙的时候这一项会随机超时，把 M17 等单子的合入拦下。
- **影响范围**：只有一个测试文件，不影响应用功能和部署内容。
- **风险**：低。本机不再发现性能退化，靠 CI 发现。
- **合入后要做的**：先合这一单，再点 M17 合入。

## 3. 审核记录
### Round 1（Claude，2026-12-19）
结论：通过。

- 改动范围：`git diff origin/main...17ac67a` 只有 `tests/test_nav_mesh_routing.py`（+7/-2），基线 942e994 即当前 origin/main。
- 功能断言未削弱：shortest 与 smart 两次 `plan_route` 的 40 步断言仍无条件执行；仅两条耗时断言（15ms / 500ms）受 `strict_perf` 控制，阈值未改。
- CI 仍校验耗时：GitHub Actions 自动设置 `CI=true`；工作流对 `fix/**` push 触发并运行 `unittest discover -s tests`，该测试无 skip。17ac67a 的 CI run 50467854913 `verify` 成功。
- 本机抽查：不设 CI 时 `tests.test_nav_mesh_routing` 9 项 OK；`CI=1` 时耗时断言生效（983ms > 500ms 失败），证明开关有效。
- 非阻塞备注：`tests/test_m11_pdf_export.py` 全天 PDF 导出在本机高负载下也会超过客户端 15s 超时，属同类问题，不在本单范围。

### 主管终审 · 2026-12-19 17:23（看板按钮）
jing 于 2026-12-19 17:23 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
