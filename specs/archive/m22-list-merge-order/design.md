# M22 清单合并与插队排序 · 详细设计

[需求](requirements.md) · [路线图](roadmap.md) · [测试](testing.md)

## 1. 单一顺序源（用户 12-19 追加）

> 「同时这两个要同步」「或者说列表顺序就是我的优先级顺序」。

`routeEditor.visible().steps`（草稿存在时为草稿，否则为确认版）是**唯一**的站序真值：

| 呈现 | 取值 |
| --- | --- |
| 合并表行序 / `#N` / 顺序输入框 / 「移到第 N 位」选项 | `steps` 的 0-based index + 1 |
| 地图弹窗 `#N` 徽标、`#popMoveTo` 当前位置 | `steps.findIndex(...)+1` |
| 地图序号徽标、PDF 清单、导出 | 后端 `route_plan` / `router.plan_route`，确认后的 `steps` |

改序后 `renderAll()` 一次重渲染全部呈现，因此三处天然同步；草稿态同步显示草稿，确认后才写入 `ui.route`。默认 `sortBy=route`，行序即访问顺序；切到「按优先级 / 按展位号」只是临时视图，顺序列仍显示真实站序，不产生第二套顺序。

## 2. 模块划分与范围

| 文件 | 范围 | 职责 |
| --- | --- | --- |
| `static/core/route_editor_list.js`（新，`route_editor*.js`） | editor | 纯函数目的地枚举 / 位置解析 / 合并表 HTML / 事件委托 / 统计与起点渲染 |
| `static/route_editor.css`（新，`static/route_editor.css`） | editor | 合并表、顺序列、次要列折叠、375px 横向滚动与移动端标签页适配 |
| `static/core/route_editor_ui.js` | editor | 选区 / 锁段事件委托同时挂到 `#listContainer` |
| `static/app.js` | 公共（≤120 行） | 只接线：创建模块、早退旧渲染、弹窗下拉改走共享目的地 |
| `static/index.html` | 公共 | 引入 CSS/JS，按钮改「紧凑 / 完整」列 |
| `static/mobile.js` | 公共 | 捕获阶段点击排除 `.list-interactive`，避免点输入框跳到地图页 |
| `static/mobile.css` | 公共 | 不动（由 `route_editor.css` 覆盖） |
| `tests/**`、`specs/**`、`docs/design/architecture.md` | 共享 | 测试、规格、架构文档同步 |

`sync_mobile_assets.py` 会 `rglob` 复制 `static/` 全量并把 `src="/core/` 改相对路径；页面统一用 `/route_editor.css`（与 `test/integration` 上 M20 第 3 期已有的同名文件一致），并在 `scripts/sync_mobile_assets.py` 补一条 `href="/route_editor.css"` → `./route_editor.css` 的离线打包改写，保证安卓 WebView 加载同一份样式。该脚本属 `offline` 范围，已在评审单 `scope_exempt` 声明理由。

## 3. 共享插队逻辑（`route_editor_list.js` 纯函数）

```
destinations({ steps, locks, selected, index })
  -> { current: index+1, options: [{ position, value, label:"移到第 N 位" }], reason }
```

- 用 `ComiketRouteGroups.splitGroups(steps.map(s => s.booth), locks, selected)` 得到可动分组；分组带 `reason`（已买站 / 选区外 / 锁链）时不给目的地。
- 对组内每个 block 的首、尾索引作为候选 `to`，调用 `ComiketRouteGroups.move(..., arrow=false)` 得到结果 ids，取被移动站 `result.indexOf(id)+1` 作为**落地位置**，去重排序。这样锁链整段移动、已买站保护、选区边界都由既有 M20 规则决定，不另写一套排序。
- `resolvePosition(details, position)`：校验 1..N 整数、`position===current` 为空操作、命中 `options` 返回 `{from: index, to: value, position}`，否则抛中文错误（越界 / 受已买站或锁定段保护）。
- 两个入口都走同一个 `apply({ details, position, move, toast })` → `move(from, to, false)` → `routeEditor.move()` → `editor.preview()`：表格数字输入、地图弹窗下拉。

**索引和显示位次**：`groups.move` 的入参是索引；用户看到的永远是「移到第 N 位」。弹窗下拉的 option value 直接存 1-based `position`，由 `apply` 解析，避免把内部索引泄漏到 UI。

### 跨天隔离

`render()` 只对 `booth.day === route.day` 且在 `steps` 中的行生成顺序控件；其它日期行标 `data-other-day`、显示日期、顺序控件禁用并提示「跨天不混排，请先切换日期」。`apply` 再次校验 `booth.day === route.day`，不依赖 UI 状态。

## 4. 合并表结构与首屏

顺序只保留徽标数字输入和拖拽把手；手机同排显示上下按钮。画师下方为展位与日期。优先级含不去，不另设去勾选。紧凑桌面行高上限 56px；手机第一行顺序、画师、已买，第二行展位、优先级。动线页清单排在参数之前，无内层纵滚。完整模式提供备注、选站、锁段、信息、预算和链接。表头只有一句说明。

底图成功以当前 SVG image 的 load 为准，错误保留失败提示；过期节点事件不写入新图。地图、悬浮提示、弹窗和清单统一使用可见 steps 的 index + 1。输入提交与打开弹窗时才计算目的地；不可达则恢复原值，过滤失焦重入。

## 5. 与 M20 草稿 / 确认的交互

```
顺序输入 / 拖拽 / ↑↓ / 弹窗移至
    -> apply() -> routeEditor.move(from,to,false)
    -> route_editor_ui.move() -> open()（无草稿则 begin 草稿）
    -> ComiketRouteEditor.move() -> preview({order})
    -> provider.previewRoute -> change() -> renderAll()
```

- `open()` 会检查 `ui.day`、加载完成、base 当前版本；失败只 toast，不改任何数据。
- `preview` 请求带 `version` / `ordered_ids` / `locks` / `unlocked`，服务端 `route_plan.draft()` 校验已买站不可移动、锁链不可拆分、当天站点完整不重复；非法位置在前端 `destinations` 阶段就被挡掉。
- 确认前 `ui.route` 不变，草稿面板显示「N 站换位」与差异，可撤销 / 取消；点「确认生效」才 `confirmRoute` 并 `displayConfirmedRoute`。
- 已买站：`splitGroups` 给「已买站或相连锁链保持原位」，顺序控件禁用，`.chk-bought` 仍可打卡；打卡后经 `refreshRouteAndRender()` 重渲染。

## 6. 文案统一

| 旧 | 新 |
| --- | --- |
| `第 N 站之后` / `第 N 站之前` / `移至…` / `整段移至…` | `移到第 N 位` |
| 无当前位置 | `第 N 位（当前）`（禁用、选中） |
| `×`（不去） | `不去` |
| `卡片视图` / `表格视图` | `紧凑` / `完整`（同一张表的次要列开关） |

## 7. 风险与边界

- `tests/test_fix_search_autofill.py` 以 vm 沙箱抽取 `renderList()`；模块用 `typeof ComiketRouteEditorList !== "undefined"` 守卫，沙箱内回退到原有分支，保证原回归不变。
- `tests/m20_browser.js` 依赖 `.route-step`、`[data-move]`、`[data-lock-index]`、`[data-route-select]`、`#popMoveTo`；合并表沿用同名标记，仅把弹窗下拉值从索引改为「移到第 N 位」的 1-based 位置，测试同步更新一处期望。
- 公共文件按 ≤120 行只接线；`app.js` 旧的卡片 / 表格分支保留作无模块时的降级路径，正常路径不会执行。
- 隐私：不新增接口、不新增数据文件、不写真实账号 / 部署地址。
