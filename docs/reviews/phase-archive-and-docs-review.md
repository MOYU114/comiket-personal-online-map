---
phase: phase-archive-and-docs
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: c913fa23d295da6ea72630277c52d19fe00d2ca8
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T02:34:00+08:00
---

# Phase Archive-and-Docs 评审单（已合入 `main` 的 12 份历史 Spec 归档至 `specs/archive/` 并更新总索引）

## 提审范围（独立治理分支 `chore/archive-and-docs` `c913fa2`，基于最新 `origin/main` `fd11e0b`，单提交，纯文档归档、零业务代码改动）
1. **48 项纯重命名移动（`R100`）**：将已正式合入 `main` 的 12 个功能/修复目录迁入 `specs/archive/`：
   - `m3-android-offline`、`m4-gps-nav`、`m5-realtime-reroute`、`m8-official-booth-cells`、`m9-route-style-playback`
   - `docs-readme-user-guide`、`fix-search-autofill`、`m10-ai-research-skill-import`、`m11-export-map-pdf`、`m12-catalog-cell-highlight`、`fix-ci-android-sdk`、`fix-x-parse-booth`
2. **保留活跃目录**：未合入 `main` 的 7 个活跃 Spec（`m13`–`m19`）完整保留在 `specs/` 根目录。
3. **`specs/README.md`**：保持「进行中 / 已归档」双表结构并同步 12 项归档索引。
4. **`specs/archive/m0-governance/testing.md`**：追加本次归档校验与测试记录。

## 基线与同步说明
- 独立 Verifier 已在干净 detached worktree（基于最新 `origin/main` `fd11e0b`）完成全量验证：112/112 OK、`check-privacy` OK、12 份归档 Spec（新旧路径）+ 7 份活跃 Spec（`m13`–`m19`）+ `m0-governance` 的 `check-spec` 全部 OK。
- `origin/main` 仍为 `fd11e0b`，分支提交 `c913fa2` 保持原样未改动。合入 `test/integration` 时 `specs/archive/fix-x-parse-booth/` 的 rename/delete 冲突取归档后的 4 份文件。

## 测试同步摘要（详见 `specs/archive/m0-governance/testing.md`）
- 治理分支 `chore/archive-and-docs`（`c913fa2`）：`python3 -m unittest discover -s tests` → **112 / 112 OK**；`agent_guard.py check-branch && check-privacy && check-spec` 全部 OK。
- 集成分支 `test/integration`（合入后）：`python3 -m unittest discover -s tests` → **112 / 112 OK**；`agent_guard.py check-privacy && check-spec specs/m0-governance` → OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
