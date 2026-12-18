# 详细设计：修复搜索框自动填充与空筛选体验（`fix-search-autofill`）

## 1. 分支与独立合入策略
- 实现分支：`fix/search-autofill`（**从最新 `main` 切出**，与 Phase 2 / M10 / M11 / M12 完全解耦，可独立提审并经看板快速合入 `main`）；
- 评审单：`docs/reviews/phase-search-autofill-review.md`，`reviewed_commit` 填写 `fix/search-autofill` 分支最新提交 SHA。

## 2. DOM 与表单隔离改造（`static/index.html`）
1. **搜索框防自动填充属性**：
   ```html
   <input
     type="search"
     id="searchInput"
     name="booth_filter_query"
     autocomplete="off"
     autocorrect="off"
     autocapitalize="off"
     spellcheck="false"
     data-lpignore="true"
     data-1p-ignore="true"
     data-form-type="other"
     placeholder="搜索画师 / 社团 / 角色 / 展位号..."
   />
   ```
2. **修改密码弹窗隔离**：
   - 将 `#pwdModalBackdrop` 内的 `#pwdCurrent` / `#pwdNew` / `#pwdConfirm` 包裹在独立的 `<form id="pwdForm" autocomplete="off" novalidate>` 中，并在表单顶部放置只读或屏幕外隐藏的 `autocomplete="username"` 占位字段（仅用于吸收浏览器密码管理器的账号关联，不影响视觉与无障碍），彻底切断浏览器向上搜寻 `#searchInput` 的启发式路径。
   - 同步确保 `#pwdForm` 的 `submit` 事件阻止默认刷新并复用原保存逻辑。

## 3. 前端状态与空状态交互（`static/app.js`）
1. **登录与登出重置**：
   - `clearSessionState()` 与 `onAuthSuccess()` 中重置 `ui.search = ""`、`ui.hallFilter = "ALL"`、`ui.pfilter = "ALL"`，并将 `#searchInput.value = ""`、`#hallFilter.value = "ALL"`；
   - 在 `loadUserData()` 完成后执行一次兜底检查：若 `#searchInput` 仍未获焦（`document.activeElement !== searchEl`）但浏览器延迟回填了与 `ui.user.email` 相同的值，自动清空并同步 `ui.search = ""`。
2. **空结果明确反馈与一键清空**：
   - 在 `renderList()` 中，当 `ui.booths.length > 0` 且 `rows.length === 0` 时，组装当前激活的筛选描述（如 `搜索词「xxx」`、`展馆「東1」`、`筛选「仅已选」`），渲染空状态文案 + `<button type="button" class="btn btn-sm btn-primary" id="btnResetListFilters">清空筛选条件</button>`（文本全部经 `escapeHtml()` 转义）；
   - 通过 `addEventListener("click", ...)`（禁止内联 `onclick=`）绑定重置逻辑：清空 `ui.search`、`ui.hallFilter = "ALL"`、`ui.pfilter = "ALL"` 并同步 DOM 控件后调用 `renderList()`。

## 4. 风险与边界
- **风险**：部分浏览器在 `DOMContentLoaded` 后 100–300ms 才触发延迟 autofill，可能不触发标准 `input` 事件或仅在 `animationstart` 触发。
- **缓解**：结合独立 `<form>` 隔离 + `type="search"` + `name="booth_filter_query"` + 登录完成后检测值等于当前用户邮箱的兜底清理，双保险杜绝误过滤。
