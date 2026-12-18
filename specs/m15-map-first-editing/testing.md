# 测试文档：M15

| 编号 | 用例 | 期望 |
| :--- | :--- | :--- |
| T15-1 | 命中检测：随机抽 200 个格子中心与 a/b 半格中心 | 100% 命中对应 `<map_id>:<block>:<number>` 与半格 |
| T15-2 | 点地图添加 `東1 ア-31` 的 a 半格 | 表单预填 `東1 ア-31a`，保存后坐标与格库一致 |
| T15-3 | 点已有摊位的格子 | 打开已有摊位，不新增 |
| T15-4 | 地图卡片改优先级 / 已买 / 移出路线 / 调序 / 删除 | 地图、路线、列表同步更新 |
| T15-5 | 框选 10 个摊位批量设为 A | 全部更新 |
| T15-6 | 显示全部摊位格时平移缩放（手机 375px、PC） | 流畅，无明显掉帧 |
| T15-7 | 安全回归：escapeHtml、无内联 onclick | 通过 |

执行命令：`python3 -m unittest discover -s tests -v`（前端逻辑用 Node 提取函数实跑，参照既有测试写法）

## 执行记录

- **分支**：`feat/m15-map-first-editing`（基于 `origin/main` `fd11e0b`）
- **新增测试**：`tests/test_m15_map_first_editing.py`（5 组用例覆盖 T15-1..T15-7）
  - `test_t15_1_spatial_index_hit_test_all_4701_cells_and_halves`：遍历 C109 全部 4,701 格（9,402 个 a/b 半格中心，含斜向 `diag_up_right` 格），2×2% 空间网格索引命中率 9,402/9,402（100%）。
  - `test_t15_2_and_t15_3_click_to_add_and_occupied_cell_detection`：点选 `東1 ア-31` a 半格精确格式化为 `東1 ア-31a` 且坐标与 `data/booth_cells_C109.json` 一致；已有摊位格（含 `ab` 双摊）命中后直接返回已有摊位不重复添加。
  - `test_t15_4_t15_5_t15_6_http_api_booth_cells_popover_and_batch`：实测 `GET /api/booth-cells?map_id=e123`（gzip + 2,187 格 + 预计算岛块）、无效 `map_id` 返回 400、`POST /api/booths` 精确落点、`POST /api/booths/batch` 框选 10 摊批量设为 `A` / 标已买、单摊 `PATCH` + `POST /api/route/order` 调序 + `DELETE`。
  - `test_t15_5_t15_6_box_select_lod_inertia_reorder_and_mode_controller`：验证框选几何命中、`< 2.5×` 岛块外框与 `>= 2.5×` 单格+a/b 分隔线双级合批 `<path>`（均带 `vector-effect="non-scaling-stroke"`，零逐格 DOM 绑定）、模式状态机 + M18 外部点选回调、平移惯性收敛与前后调序边界。
  - `test_t15_7_csp_security_syntax_and_offline_parity`：验证零内联 `onclick=`、`escapeHtml()` 全覆盖、全部修改 JS 文件 `node --check` 通过。
- **全量回归与门禁**：
  - `python3 -m unittest discover -s tests -v`：117/117 OK（30.5s）
  - `node --check static/core/map_editor.js static/core/data_provider.js static/app.js static/mobile.js`：全部通过
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m15-map-first-editing`：全部 OK
