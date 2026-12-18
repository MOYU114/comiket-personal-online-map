---
phase: phase-docs-readme
specs:
  - specs/docs-readme-user-guide
branch: test/integration
reviewed_commit: ae6f973ac3224771451fd6d4ddc2e82665507121
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:15:00+08:00
---

# Phase Docs-README 评审单（README 改写为中文用户指南，技术内容移到 docs/）

## 提审范围（分支 `docs/readme-user-guide`，基于 `main` `c1d5117`，纯文档改动）
1. **`README.md`**：重写为面向普通用户的中文指南：GitHub Stars 与 License 徽章、功能介绍、分步使用指南（登录、添加摊位、地图与路线、会场使用、Google 表格同步、邮箱用户 CSV 导入导出、手机与 Android App）、最简自部署、文档索引、常见问题、免责声明。按钮名称取自 `static/index.html`。
2. **新增 `docs/deployment.md`**：环境变量表、Docker、Cloud Run + GCS、Google 登录与 `drive.file` 云盘配置、Android APK 构建。
3. **新增 `docs/development.md`**：技术概览（原 README「核心特性」）、更新后的目录结构（矢量 SVG 地图、`static/core/`、`mobile/`）、开发与测试、换届更新（`fetch_maps.py` + `build_booth_cells.py`）、贡献流程。
4. **新增 `docs/api.md`**：REST API 列表，按当前 `backend/server.py` 更新（补上 `google-token`、`password`、`refresh-heat`、`cloud/create-sheet`、`cloud/pull/preview`，`/api/route` 补 `ticket` 参数）。
5. **新增 `docs/roadmap.md`**：已上线（M0–M6、M8、M9）与计划中（fix-search-autofill、M10–M12、多语言）功能。
6. **新增 `specs/docs-readme-user-guide/`** 四件套。

> 备注：未修改 `specs/README.md` 总索引，避免与 `test/integration` 上 M10–M12 规划行冲突；多语言 README 为后续单独任务。

## 测试同步摘要（详见 `specs/docs-readme-user-guide/testing.md`）
- 分支 `docs/readme-user-guide`：`python3 -m unittest discover -s tests` → **79 / 79 OK**
- 相对链接全部存在；README 按钮名称与 `static/index.html` 对照通过
- `agent_guard.py check-privacy`、`check-spec specs/docs-readme-user-guide`：**OK**

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->
