# Task Roadmap（`fix-search-autofill`）

> **角色分工**：本 Spec 由 Planner 定稿；代码实现、单测编写与提审由实现 Agent 在独立分支 `fix/search-autofill`（从最新 `main` 切出）完成。

- [x] **T0（Planner）**：完成根因定位与 `specs/fix-search-autofill/` 四件套定稿
- [x] **T1（Coder）**：改造 `static/index.html` 中 `#searchInput` 防自动填充属性（同步补齐 `static/styles.css` 与 `static/mobile.css` 的 `input[type="search"]` 样式），并将修改密码弹窗输入框隔离到独立 `<form id="pwdForm" autocomplete="off" novalidate>`（含屏外只读 `autocomplete="username"` 占位字段）
- [x] **T2（Coder）**：更新 `static/app.js` 登录/登出搜索与筛选态重置（`resetListFilters`）、延迟/非聚焦邮箱误填兜底清理（`clearAutofilledSearchIfNeeded`）、`#pwdForm` `submit` 事件绑定，以及空结果筛选说明 + 一键「清空筛选条件」按钮 `#btnResetListFilters`（严格 CSP，零内联 `onclick=`，`escapeHtml()` 全转义）
- [x] **T3（Coder）**：补充回归测试 `tests/test_fix_search_autofill.py`（DOM 树与 `<form>` 隔离校验、CSS `type="search"` 样式校验、CSP 合规校验及 Node 沙箱实测 `renderList` / `clearAutofilledSearchIfNeeded` / `#btnResetListFilters`），跑通全量 82 项单测与 `node --check static/app.js`
- [ ] **T4（Coordinator）**：`testing.md` 已在 `fix/search-autofill` 分支同步更新，待独立验证通过后合入 `test/integration` 并在同一次推送中提交 `docs/reviews/phase-search-autofill-review.md`（`reviewed_commit` 填 `fix/search-autofill` 分支最新提交）
