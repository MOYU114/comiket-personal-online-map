---
phase: phase-fix-ci-pymupdf
specs:
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: 4872592fc05a05a4bf48a72448789895cc4de315
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:18:42+08:00
---

# Phase Fix-CI-PyMuPDF 评审单（热修：CI `verify` 缺少 PyMuPDF 导致 `test_m11_pdf_export.py` 导入失败）

## 背景与根因
- `main` 合入 M11 后，GitHub Actions `verify` 任务失败：`tests/test_m11_pdf_export.py` 第 17 行裸写顶层 `import fitz`，而 `verify` 任务未安装 `requirements-cloud.txt` 中的 `pymupdf`。

## 提审范围（独立热修分支 `fix/ci-pymupdf` `4872592`，基于最新 `origin/main` `177183b`，单提交，3 文件 +17/-1）
1. **`.github/workflows/ci-release.yml`**：在 `verify` 任务运行单测前新增 `Install Python Cloud Dependencies`（`python3 -m pip install --upgrade pip && pip install -r requirements-cloud.txt`）。
2. **`tests/test_m11_pdf_export.py`**：将顶层 `import fitz` 改为 `try/except ImportError`（`fitz = None`），对 5 个依赖 `fitz` 的测试方法加 `@unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")`，其余 3 个不依赖 `fitz` 的测试（鉴权、缺 PyMuPDF 返回 503 JSON、前端按钮/CSP 与 Markdown 兼容）在无 `fitz` 环境下仍正常执行。
3. **`specs/m11-export-map-pdf/testing.md`**：同步本次修复及全量 / 无 `fitz` 双场景实测记录。

## 基线与同步说明
- 独立 Verifier 已在干净 worktree 验证 rebase 前提交 `3cf20d3`（基于 `6dbe5f5`）：108/108 OK、阻塞 `fitz` 时 8 项中 3 通过 / 5 干净跳过（0 错误）、`check-privacy` / `check-spec` OK。
- 因 `origin/main` 已前进至 `177183b`（`phase-plan-m17`），integrator 已将 `fix/ci-pymupdf` 无冲突 rebase 至 `177183b`（新 HEAD `4872592`，代码无变化）并重跑全量测试通过。

## 测试同步摘要（详见 `specs/m11-export-map-pdf/testing.md`）
- 热修分支 `fix/ci-pymupdf`（`4872592`）：`python3 -m unittest discover -s tests` → **108 / 108 OK**（0 skips / 0 failures）；`agent_guard.py check-branch && check-privacy && check-spec specs/m11-export-map-pdf` → OK。
- 集成分支 `test/integration`（合入后）：`python3 -m unittest discover -s tests` → **108 / 108 OK**；`agent_guard.py check-privacy && check-spec specs/m11-export-map-pdf` → OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-19）

审核基线: 4872592fc05a05a4bf48a72448789895cc4de315

结论：**APPROVED_TERMINATE**。

- 对症：main 自 M11 合入后 CI 的 `verify` 失败，原因是测试文件顶层 `import fitz` 而 CI 没装 PyMuPDF。本单在 verify 作业里安装 `requirements-cloud.txt`，并把依赖 fitz 的 5 个用例加 `skipUnless`，缺库时跳过而不是整个文件报错。
- 实测：Python 3.14 且**不装 PyMuPDF** 时 108 个测试 OK（跳过 5 个）；本机装了 PyMuPDF 时 108 个全跑 OK；本分支在 GitHub 上的 CI 为 success。
- 合并演练：本单 + worktree 规则 + X 展位解析 + 需求重整一起合到最新 main，无冲突，111 个测试 OK，`check-privacy` OK。

#### 合入说明（给 jing）
- **改了什么**：GitHub 自动检查补装 PDF 库；PDF 相关测试在没装库的环境里自动跳过。
- **为什么**：M11 合入后 main 的 GitHub 检查一直是红的，安卓安装包也被连带跳过。
- **影响范围**：只改 CI 配置和测试，**不需要重新部署**。
- **风险**：很低。
- **测试**：本机有库、无库两种环境都通过；GitHub 上本分支检查已变绿。
- **合入后要做的**：看一眼 GitHub Actions，main 的检查和安卓安装包构建应恢复为绿色。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）

### 主管终审 · 2026-12-19 01:18（看板按钮）
jing 于 2026-12-19 01:18 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
