# M42 Testing

## 回归范围

- tests/m42_viewport_sync_browser.js：真实 Chrome，覆盖 1440×900 桌面和 375×812 移动端。
- tests/m40_panel_resizer_browser.js：M40 左右/上下拖拽、localStorage 持久化、双击复位、编辑弹窗和移动端隐藏。
- node --check：M42 改动涉及的前端脚本及全量静态脚本。
- scripts/agent_guard.py run-tests --env without-pymupdf 与 --env with-pymupdf：完整 Python unittest + Node 检查。

## 已执行

| 检查 | 结果 |
| --- | --- |
| M42 真 Chrome 浏览器回归 | PASS：桌面齐屏、独立滚动、sticky 表头、地图→清单、筛选隐藏提示、清单→地图、双向 hover、移动端 |
| M40 真 Chrome 浏览器回归 | PASS：真实 pointer 拖拽、持久化、双击复位、布局、编辑弹窗和移动端 |
| node --check static/app.js static/core/route_editor_list.js static/core/panel_resizer.js | PASS |

最终提交 SHA、远端 CI run ID 与双环境全量测试摘要在提交完成后补入本文件与对应 docs/reviews/phase-m42-review.md。
