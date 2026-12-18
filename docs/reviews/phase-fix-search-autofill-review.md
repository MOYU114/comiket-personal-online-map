---
phase: phase-fix-search-autofill
specs:
  - specs/fix-search-autofill
branch: test/integration
reviewed_commit: 06178ba67dceda8a55e359e8254e9a91cf2c74a0
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:45:00+08:00
---

# Phase Fix-Search-Autofill 评审单（热修：浏览器密码管理器把登录邮箱自动填入摊位搜索框 `#searchInput`）

## 提审范围（独立修复分支 `fix/search-autofill` `06178ba`，基于最新 `origin/main` `01f85c4`）
1. **`static/index.html`**：`#searchInput` 改为 `type="search"` 并加反自动填充属性（`name="booth_filter_query"`、`autocomplete="off"`、`data-lpignore` / `data-1p-ignore` / `data-form-type="other"` 等）；改密弹窗 `#pwdCurrent` / `#pwdNew` / `#pwdConfirm` 包入独立 `<form id="pwdForm" autocomplete="off">`（含屏幕外只读用户名陷阱）。零内联 `onclick=`。
2. **`static/styles.css` / `static/mobile.css`**：`input[type="search"]` 样式与 `text` 对齐，新增 `.list-empty-state` 等样式。
3. **`static/app.js`**：`resetListFilters()` 在 `onAuthSuccess` / `clearSessionState` 清空搜索；`clearAutofilledSearchIfNeeded()` 兜底清除疑似邮箱自动填充；`#pwdForm` submit 处理；空筛选状态显示（`escapeHtml()` 转义的）当前生效筛选，并提供 CSP 安全的 `#btnResetListFilters` 一键清空按钮（`addEventListener`）；`renderList()` 空态提示文案按 M10 统一为「➕ 添加摊位」。
4. **`tests/test_fix_search_autofill.py`**（3 项）、`specs/fix-search-autofill/` 四件套同步。

## 基线与同步说明
- 作者原基于 `cb016e1`，integrator 已 rebase 至 `main` `01f85c4`：`specs/fix-search-autofill/{roadmap,testing}.md` 与 `main` 上的 Spec 出现 add/add 冲突，采用功能分支版本（仅勾选与实测记录）。
- 按协调员要求追加一个小提交，把 `renderList()` 两处空态文案「➕ 从 X 链接添加」改为「➕ 添加摊位」，以与 M10 更名及其测试一致（M10 `test_m10` 断言 `static/app.js` 不含旧文案）。
- 合入 `test/integration` 时，`static/app.js` 空态块与 M10 合入后的 `main`-衍生内容冲突，取本修复版本（已含新文案）。
- 作者提审前由独立 Verifier 对 rebase 前 `13a188e` 验证通过（82/82）。

## 测试同步摘要（详见 `specs/fix-search-autofill/testing.md`）
- 修复分支 `fix/search-autofill`（`06178ba`）：`python3 -m unittest discover -s tests` → **82 / 82 OK**；`node --check static/app.js` OK；`check-privacy` / `check-spec specs/fix-search-autofill` OK。
- 集成分支 `test/integration`（合入 M10 + 本修复 + M12 后）：`python3 -m unittest discover -s tests` → **96 / 96 OK**。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）
