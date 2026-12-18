# 设计：M16 `m16-heat-weight-settings`

## 1. 数据
- `user_settings.planner_weights`（JSON，缺省时用代码默认值）：
  ```json
  {
    "tier_base": {"shutter":95,"wall":72,"corporate":65,"corner":48,"island":20},
    "double_bonus": 8,
    "component_weights": {"tier":0.45,"risk":0.15,"engagement":0.25,"followers":0.15},
    "risk_points": {"venue_only":50,"menu_ready":15,"is_r18":10,"is_double":15},
    "priority_urgency": {"S":1.45,"A":1.15,"B":0.72,"C":0.45},
    "missing_strategy": "mean"
  }
  ```
- 摊位新增列：`heat_override`（0–100，可空）、`popularity_preset`（`cold|normal|hot|very_hot`，可空）。`CSV_FIELDS`、导入导出、Google 表格同步、离线 SQLite 表结构同步加列（旧文件缺列时按空处理）。

## 2. 计算流程（`plan_route` 内）
1. 对每个摊位先算各子分数：`tier_score`、`risk_score`、`eng_score`（有数据才有）、`fol_score`（有数据才有）；`popularity_preset` 映射为 eng/fol 子分数（如 cold 20 / normal 45 / hot 70 / very_hot 90）。
2. 按 `missing_strategy` 补齐缺失的 `eng_score`、`fol_score`：
   - `mean`/`median`：在同一天、有该项的摊位子分数上求平均/中位数；不足 3 个扩大到全部天；仍为空用 50；
   - `ignore`：沿用旧的去掉后重新归一。
3. `heat = Σ w_i * score_i / Σ w_i`（`ignore` 时分母只含有数据的项）；`heat_override` 非空时直接取它。
4. reasons 中对补齐项追加「(估算)」。

## 3. 接口
- `GET/POST /api/settings/planner`（读取 / 保存，带取值范围校验）；
- `/api/route` 读取当前用户设置；离线 App 从本地 SQLite 读取。
