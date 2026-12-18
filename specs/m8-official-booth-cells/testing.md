# M8 · 官方 PDF 摊位格精确建模与 a/b 半格拆分 — 测试文档

## 1. 测试计划

| 编号 | 测试项 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T8-1 | 官方 PDF 全量格提取与格数核对 | `e123`（36 岛列 2,096 + 壁 91 = 2,187）、`e7`（22 岛列 966 + 壁 48 = 1,014）、`w12`（32 岛列 1,368 + 壁 132 = 1,500），总计 **4,701 格**零遗漏 | ✅ 通过 |
| T8-2 | `a` / `b` / `ab` 方向与半格包含 | 覆盖 `up`/`down`/`left`/`right`/`diag_up_right` 五类走向，4,701 格 × 3 后缀全量校验通过 | ✅ 通过 |
| T8-3 | 壁/シャッター/角落/岛抽检与误差报告 | 34 组重点摊位抽检全部命中对应半格与正确 `booth_tier`，输出旧公式 vs CAD 误差报告 | ✅ 通过 |
| T8-4 | 查表未命中降级 `exact: False` | 缺号（`東3 ア-89a`、`西2 あ-18a`）、越界（`東7 N-20a`、`東1 イ-58a`、`西1 に-28b`）返回 `exact: False`，前端坐标预览/列表/弹窗/Pin 标注“估算位置” | ✅ 通过 |
| T8-5 | 全量后端回归与前端语法/CSP 检查 | `unittest discover -s tests -v` 61/61 全绿，`node --check` 与 `agent_guard.py` 全部通过 | ✅ 通过 |

## 2. 误差对比报告（旧经验公式 vs 官方 CAD 摊位格，1800×1270 画布）
执行命令：`python3 scripts/verify_booth_cells.py`
- **核对结论**：`PASS (errors=0)`，总计 **4,701 格**（`e123=2,187`, `e7=1,014`, `w12=1,500`），全部 4,701 格的 `a`/`b`/`ab` 均严格落在各自对应半格/整格内（CAD 自误差 `0.0 px`）。
- **消除的旧公式误差统计**：
  - 总体：平均 **15.16 px**（1.071%），中位 **8.51 px**，P95 **35.87 px**，最大 **439.71 px**（34.536%）；
  - 分馆：`e123` 平均 12.71 px / 最大 159.24 px；`e7` 平均 18.84 px / 最大 305.31 px；`w12` 平均 16.24 px / 最大 439.71 px；
  - 分档位：`island` 平均 12.20 px、`corner` 平均 16.08 px、`shutter` 平均 39.16 px（最大 375.29 px）、`wall` 平均 65.25 px（最大 439.71 px，如 `西1 め-15ab` 由 `[7.8, 57.85]` 修正至真实底壁 `[10.24, 92.3]`）。

## 3. 实测记录
- **特性分支 `feat/m8-official-booth-cells` · `2026-12-18 22:05 +08:00`**：
  - `python3 scripts/build_booth_cells.py --event C109` → 生成 `data/booth_cells_C109.json`（4,701 格，1195.9 KB）
  - `python3 scripts/verify_booth_cells.py` → **PASS (errors=0)**
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m8-official-booth-cells` → **OK**
  - `python3 -m unittest discover -s tests -v` → **61 / 61 PASS**（`9.871s`，含新增 `tests/test_booth_cells.py` 6 组端到端与精度测试）
  - `node --check static/app.js` → **OK**

- **集成回归（`test/integration` 合并 archive + M8 + M9 + M3 + M4 + M5）· `2026-12-18 22:22 +08:00`**：
  - `python3 scripts/verify_booth_cells.py` → **PASS (errors=0, 4,701 格)**
  - `python3 -m unittest discover -s tests -v` → **74 / 74 PASS**（`11.033s`，Python `coords.py` 与 M3 `static/core/coords.js` 精确半格查表 100% 对齐）。
- **Phase 2 Round 1 评审修复（`fix/phase-2-review` · R4）· `2026-12-18 22:41 +08:00`**：
  - **R4**：移除 `backend/coords.py` 与 `static/core/coords.js` 找不到对应届次格表时静默回退 `booth_cells_C109.json` 的行为；非 C109 届次（如 `C110`）缺表时返回空表并清晰降级为估算坐标（`exact: false`）；同时为 `setBoothCells` 增加 `event_code` 隔离；
  - 新增 `test_r4_non_c109_event_without_table_degrades_to_estimated_exact_false` 双端回归通过，全量 **78 / 78 PASS**。
