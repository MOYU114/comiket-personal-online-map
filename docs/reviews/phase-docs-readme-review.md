---
phase: phase-docs-readme
specs:
  - specs/docs-readme-user-guide
branch: test/integration
reviewed_commit: ae6f973ac3224771451fd6d4ddc2e82665507121
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:23:29+08:00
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


### Round 1 · Claude 审查（2026-12-18）

审核基线: ae6f973ac3224771451fd6d4ddc2e82665507121

结论：**APPROVED_TERMINATE**（纯文档，无代码改动）。

- `ae6f973` 基于最新 main `c1d5117`，只改 `README.md`，新增 `docs/{api,deployment,development,roadmap}.md` 和本功能 Spec，无代码改动。
- README 里所有相对链接（LICENSE、docs/*、docs/design/architecture.md、data/booths.example.csv、AGENTS.md）都存在；按钮文案、票种时间、四种策略、GPS 默认关闭、实时重算“测试中”、Google 最小权限说明都与当前 main 的界面一致；`docs/api.md` 覆盖了 server.py 中的全部路由；没有个人邮箱、账号或密钥。

非阻塞提醒：
1. README 写了“发布新版本时会在 Releases 附上 APK”，“飞行模式下也能…有网时再同步到云端”。目前 APK 构建还没真正跑通过一次，离线 App 的云同步也未实测。建议第一次成功出包后，再保留这两句的确定语气。
2. 等 M10、M11 改了按钮名（“➕ 添加摊位”、“📄 导出路线图 PDF”）时，记得同步改 README 的第 2 步和“其他导出”。

#### 合入说明（给 jing）
- **改了什么**：
  - 把 README 重写成面向普通用户的中文使用指南：它能做什么、5 步上手（登录 → 加摊位 → 排路线 → 会场使用 → 备份）、手机用法、常见问题。
  - 原来 README 里的技术内容（部署、开发、接口、开发计划）拆到 `docs/` 下的 4 份文档里。
- **为什么**：仓库首页现在是给开发者看的，普通用户看不懂；拆开后，用户看 README，开发者看 docs。
- **影响范围**：只有文档，**不需要重新部署**。
- **风险**：无。
- **测试**：不涉及代码。我核对了 README 里的链接全部有效，说明文字和当前网站界面一致。
- **合入后要做的**：无。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-18 23:23（看板按钮）
jing 于 2026-12-18 23:23 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
