# M42 详细设计

## 布局

桌面媒体查询只在 min-width: 1141px 生效。body 变为纵向 flex 容器，.topbar 和 .kpi-strip 不收缩，.workspace 以 flex: 1 1 auto; min-height: 0 占满剩余高度。工作区沿用 M40 三列网格：地图面板、#workspaceSplit、清单面板。

#mapPanel 采用纵向 flex。面板头、工具栏、GPS/草稿提示不收缩；#mapStageWrap 默认 flex 吃满剩余高度，#mapHeightSplit 继续通过 panel_resizer.js 写入 --map-height 并持久化；动线概览在固定的紧凑高度内使用内部滚动。编辑弹窗打开时，现有 route editor 继续搬移地图、动线和清单节点，桌面锁高规则不改变 modal 的 100dvh 全屏行为。

清单面板同样采用纵向 flex。panel-header、.filter-bar 和 #selectedHiddenNotice 固定，#listContainer 是唯一的内部滚动容器。表头的 sticky 定位相对该容器计算，不使用无约束的 scrollIntoView。

## 选中同步

ui.selectedBoothId 是唯一选中源。地图 pin 的既有点击路径最终调用 openBoothPopover(id)，该函数渲染两侧后调用 revealSelectedListItem，按容器和行的相对 getBoundingClientRect() 计算居中目标并对 #listContainer 调用 scrollTo({ behavior: "smooth" })。列表行的点击路径调用既有 focusBooth(id)，通过显式 revealList: false 避免点击行后再次把右侧列表强行居中。

setCrossHover 直接在 .map-pin 与 .booth-row/.route-step/.booth-card 上切换 .is-hovered，不调用 render。地图和列表都使用事件委托或动态节点监听，因此重绘后不会留下旧节点监听器。

## 筛选隐藏提示

renderList 在筛选结果确定后调用 updateSelectedHiddenNotice。提示内容通过 textContent 写入，避免动态文本进入 HTML；点击按钮调用现有 resetListFilters，再用同一容器居中函数定位选中行。提示只在选中摊位属于当前视图且被当前筛选排除时出现。

## 安全与兼容

清单行继续复用 route_editor_list.js 的 escapeHtml/安全链接渲染。.col-edit 通过渲染分支在 ui.editingRoute 为 false 时完全省略，使表头、单元格和 colspan 保持一致。所有锁高规则均位于桌面媒体查询，移动端不继承 overflow: hidden。
