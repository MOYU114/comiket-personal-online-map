---
phase: phase-fix-ci-pymupdf
specs:
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: 4872592fc05a05a4bf48a72448789895cc4de315
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T00:58:00+08:00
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

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
