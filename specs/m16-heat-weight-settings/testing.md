# 测试文档：M16

| 编号 | 用例 | 期望 |
| :--- | :--- | :--- |
| T16-1 | 默认设置 + `missing_strategy=ignore` | 路线与改动前版本逐项一致 |
| T16-2 | 同类型 6 个摊位，3 个有 X 数据 | `mean` 下无数据摊位的 eng/fol 子分数 = 有数据 3 个的平均 |
| T16-3 | 同一天有数据 < 3 个 | 扩大到全部天；全无数据时取 50 |
| T16-4 | `median` | 取中位数 |
| T16-5 | 手动热度分 88 | 热度直接为 88 |
| T16-6 | 热度档位 hot | eng/fol 子分数按预设映射 |
| T16-7 | 修改权重后恢复默认 | 与默认结果一致 |
| T16-8 | 越界参数（负数、>100、权重全 0） | 接口拒绝并提示 |
| T16-9 | Python 与 JS 同输入 | 黄金测试 0 差异 |
| T16-10 | 旧 CSV / Sheets 无新列 | 正常导入，新列为空 |

执行命令：`python3 -m unittest discover -s tests -v`

## 执行记录
- 日期：2026-12-19
- 分支：`feat/m16-heat-weight-settings`（基于 `origin/main` `fd11e0b`）
- 新增测试文件：`tests/test_m16_heat_weight_settings.py`（11 项，覆盖 T16-1 ～ T16-10、`/api/settings/planner` 读写/预览/400 校验、离线 SQLite 持久化与迁移、前端严格 CSP 与元素校验）
- 全量单测：`python3 -m unittest discover -s tests -v` → **Ran 123 tests in 29.101s — OK**（0 失败，0 跳过）
- JS 语法检查：`node --check static/app.js static/core/router.js static/core/data_provider.js` → 全部通过
- 黄金向量 parity：`scripts/export_golden_vectors.py` 重新导出 24 coord + 6 route 向量，`test_m3_android_offline.py` 与 `test_t16_9_python_js_parity_on_m16_scenarios` 均 0 差异通过
- 门禁校验：`python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m16-heat-weight-settings` → 全部 OK

## Round 2 修复与复验记录（2026-12-19）
- 分支：`feat/m16-heat-weight-settings`（已合并最新 `origin/main` `5b55935` 含 M14）
- R1 修复：合入 `origin/main` 并解决 `docs/api.md`、`static/core/data_provider.js` 冲突，同时保留 M14 可空社交指标（`-1` 哨兵 → `null`）与 `catalog_color_map` 及 M16 `planner_weights` / `heat_override` / `popularity_preset` 离线 SQLite Schema 与迁移；新增 `test_r1_m14_nullable_followers_imputed_in_python_and_offline_js` 验证 `followers=None` 在 Python/Web 与离线 JS `ComiketRouter` / `AndroidSqliteProvider` 均按 `(估算)` 计算且结果一致。
- R2 修复：`_parse_heat_override` / `_parse_popularity_preset`（Python）与 `parseHeatOverride` / `parsePopularityPreset`（JS）支持 `strict` 开关；直接编辑接口保持严格校验，批量 CSV/Sheet 导入及 `merge_user_booths` / `replace_user_booths` / `importRows` 对非法值（如 `heat_override="很热"`、`popularity_preset="invalid"`）按 `None` 容错不中断整批，并在 `catalog_csv.preview`（Python 与 JS）和预览表格状态列输出含行号的告警；新增 `test_r2_tolerant_batch_import_and_preview_warnings` 回归测试。
- 全量单测：`python3 -m unittest discover -s tests -v` → **Ran 130 tests — OK**（0 失败，0 跳过）
- JS 语法检查：`node --check static/app.js static/core/router.js static/core/data_provider.js static/core/catalog_csv.js` → 全部通过
- 门禁与无冲突合并预检：`agent_guard.py check-branch && check-privacy && check-spec specs/m16-heat-weight-settings` 与 `git merge-tree --write-tree origin/main HEAD` → 全部通过
