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
- **实现验证记录**：待实现 Agent 在 `fix/search-autofill` 分支完成开发与全量测试后补充。
