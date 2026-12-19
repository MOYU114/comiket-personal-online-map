# M22 第 1 轮修复回归（原始记录附后）

基于 809f5fc 的修复，最终 SHA 与双环境记录按原评审单 reviewed_commit 查询。执行 `NODE_PATH=/private/tmp/pw/node_modules M22_SCREENSHOTS=specs/m22-list-merge-order/design node tests/m22_browser.js` 和 `NODE_PATH=/private/tmp/pw/node_modules node tests/m20_browser.js`，各 1440 Web、375 Capacitor SQLite 桥接通过；非真机。

紧凑宽度 579/579、353/353；桌面 45px 行高。自动滚动前首个已买框 453–469、348–368px，中心命中且可用。失败底图、过期事件、切馆返回的格子/6 徽标/路线、错位 99→5、不可达恢复和失焦提示均覆盖。六图已重截。总览选入口后验证拖拽、选区、锁段、连续移动、确认与重载。最新门禁命令：`python3 scripts/agent_guard.py run-tests` 和 `python3 scripts/agent_guard.py check-submit docs/reviews/phase-m22-review.md`。

## 历史：首次提审（非本轮证据）

# M22 清单合并与插队排序 · 测试记录

[需求](requirements.md) · [设计](design.md) · [路线图](roadmap.md)

## 测试计划与用例对应

| 用例 | 位置 | 覆盖 |
| --- | --- | --- |
| `test_destination_labels_and_single_source_order` | `tests/test_m22_list_merge_order.py` | 目的地标签统一、当前位置、单一顺序源 |
| `test_insert_shifts_everyone_and_tail_head` | 同上 | 插队顺延、首尾、越界/非整数拒绝 |
| `test_locked_chain_and_bought_station_are_protected` | 同上 | 已买项、锁链整段移动不拆分 |
| `test_selected_range_and_cross_day_guard` | 同上 | 跨天不混排、选区边界 |
| `test_apply_uses_m20_draft_move_and_never_writes_directly` | 同上 | 与确认动线交互：只走 `move()` 草稿，不直接写库 |
| `tests/m22_browser.js` | 浏览器 | 一张表、三处同步、撤销/确认、已买、跨天、1440px/375px 实测 |

## 执行命令

```bash
python3 -B -m unittest discover -s tests -q
python3 -B -m unittest tests.test_m22_list_merge_order -q
python3 scripts/agent_guard.py check-branch
python3 scripts/agent_guard.py check-privacy
python3 scripts/agent_guard.py check-spec specs/m22-list-merge-order
python3 scripts/sync_mobile_assets.py
NODE_PATH=/private/tmp/pw/node_modules M22_SCREENSHOTS=specs/m22-list-merge-order/design node tests/m22_browser.js
```

## 实测记录（特性分支）

- **全量单测**：`python3 -B -m unittest discover -s tests -q` → **Ran 290 tests, OK (skipped=1)**（原 285 + 新增 5 个纯函数用例）。中途一次并发负载下 `test_tc_m13_08_performance_benchmark` 因 841ms > 500ms 阈值偶发失败，单独重跑 8.5s 通过、再次全量全绿；该用例为纯 Python 路网性能基准，本分支未改 `backend/router.py`。
- **M22 纯函数**：`python3 -B -m unittest tests.test_m22_list_merge_order -q` → 5/5 通过。
- **浏览器**：`M22_SCREENSHOTS=... node tests/m22_browser.js` → `1440px HTTP + SQLite OK`、`375px Capacitor SQLite bridge OK`，控制台 `pageerror` 为空、无 `/api/route/order` 旧写入。桌面为登录态 HTTP + 服务端 SQLite；375px 为 Chrome 模拟 Capacitor 插件接 `node:sqlite` 真库并拦截所有 `/api/` 请求（断网离线路径）。
- **离线一致性**：`python3 scripts/sync_mobile_assets.py` 复制 42 个文件，`mobile/www/core/route_editor_list.js`、`mobile/www/route_editor.css` 到位，`index.html` 的 `src="/core/route_editor_list.js"` 自动改写成 `./core/route_editor_list.js`，`href="/route_editor.css"` 改写成 `./route_editor.css`；375px 离线桥接实测通过。
- **门禁**：`check-branch` / `check-privacy` / `check-spec specs/m22-list-merge-order` 均 OK；公共文件改动 `static/app.js` 22+15、`static/index.html` 4+2、`static/mobile.js` 2+1 行，均 < 120 行。
- **回归说明**：`tests/m20_browser.js` 的 `#popMoveTo` 值由 0-based 站索引改为 1-based「移到第 N 位」，对应一行期望由 `"3"` 改为 `"4"`（语义等价，仍落在第 4 位）。该脚本在 `origin/main` 基线与本分支都会在 `tests/m20_browser.js:217` 因 `#entrySelect` 被 `hall_entrances.js` 隐藏而超时（**既有基线失败，非本次改动引入**），故 M22 另用 `m22_browser.js` 覆盖合并表与确认动线全流程。

## 截图（1440px / 375px）

| 文件 | 内容 |
| --- | --- |
| `design/merged-list-1440.png` / `merged-list-375.png` | 合并后的单一清单表，7 个主列与可编辑顺序列 |
| `design/merged-popover-1440.png` / `merged-popover-375.png` | 地图弹窗「第 N 位（当前）」与统一文案 |
| `design/merged-draft-1440.png` / `merged-draft-375.png` | 插队后的 M20 草稿态：列表顺序与确认面板同步 |

## 集成复测 95757ea99c8d654e100c42653668e72dbe165ccc
特性 run-tests 双环境通过，集成 run-tests --no-record 双环境通过。两套浏览器脚本双端通过；集成版含 P3 全屏侧栏复用与 E1a/E1b 入口。
