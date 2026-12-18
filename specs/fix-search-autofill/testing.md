# 测试计划与实测记录（`fix-search-autofill`）

## 1. 测试计划
1. **HTML 属性与表单隔离校验**：
   - 断言 `#searchInput` 具备 `type="search"`、`autocomplete="off"`、`name="booth_filter_query"`；
   - 断言 `#pwdCurrent` / `#pwdNew` / `#pwdConfirm` 位于独立 `<form>` 内，不与 `#searchInput` 共享无表单文档流；
   - 断言全文件零内联 `onclick=`（严格 CSP）。
2. **前端逻辑校验（Node / Python 回归测试）**：
   - 断言 `clearSessionState()` 与 `onAuthSuccess()` 会清空 `ui.search` 与 `#searchInput.value`；
   - 断言存在空结果一键清空按钮 `#btnResetListFilters` 且输出经 `escapeHtml()` 转义；
   - `node --check static/app.js` 语法通过。
3. **浏览器手工实测项（Coder 提审前记录）**：
   - 在已保存账号密码的 Chrome 中重新登录，确认 `#searchInput` 为空、右侧卡片/表格立即展示全部摊位；
   - 输入不存在的词后点击「清空筛选条件」，确认列表立即恢复。

## 2. 实测记录
- **Spec 定稿时间**：`2026-12-18 23:02 +08:00`（Planner）
- **实现分支**：`fix/search-autofill`（基于 `origin/main` `cb016e1`）
- **新增回归用例**：`tests/test_fix_search_autofill.py`（3 项测试）
  - `test_search_input_and_password_form_isolation_in_html`：解析 `static/index.html` DOM 树，断言 `#searchInput` 具备 `type="search"`、`name="booth_filter_query"`、`autocomplete="off"`、`autocorrect="off"`、`autocapitalize="off"`、`spellcheck="false"`、`data-lpignore="true"`、`data-1p-ignore="true"`、`data-form-type="other"`；断言 `#pwdUsernameTrap`、`#pwdCurrent`、`#pwdNew`、`#pwdConfirm`、`#btnPwdSave` 均隔离在 `#pwdForm`（`autocomplete="off"` + `novalidate`）内且零内联 `onclick=`；
  - `test_css_supports_type_search_on_desktop_and_mobile`：断言 `static/styles.css` 与 `static/mobile.css` 均覆盖 `input[type="search"]`、`.list-empty-state` 与 `.sr-only-autofill`；
  - `test_app_js_syntax_and_runtime_behavior_in_node`：通过 `node --check static/app.js` 语法检查，并在 Node `vm` 沙箱执行 `static/app.js` 实际函数验证：
    1. 未聚焦状态下邮箱自动填充被 `clearAutofilledSearchIfNeeded()` 与 `onSearchInputChange()` 自动清空，已聚焦手动输入不被误清；
    2. `clearSessionState()`、`onAuthSuccess()` 与 `loadUserData()` 均正确调用 `resetListFilters(false)` / `clearAutofilledSearchIfNeeded()`；
    3. 空筛选状态对 XSS 载荷执行 `escapeHtml()` 转义、展示当前搜索词/展馆/筛选标签、渲染 CSP 安全的 `#btnResetListFilters` 且点击后立即恢复全部摊位列表。
- **执行命令与结果**：
  - `python3 -m unittest discover -s tests -v` → **82 tests OK**（0 failures, 0 errors, 0 skipped）
  - `node --check static/app.js` → **PASS**（exit 0）
  - `python3 scripts/agent_guard.py check-branch` → **`[agent_guard] OK (check-branch)`**
  - `python3 scripts/agent_guard.py check-privacy` → **`[agent_guard] OK (check-privacy)`**
  - `python3 scripts/agent_guard.py check-spec specs/fix-search-autofill` → **`[agent_guard] OK (check-spec)`**
