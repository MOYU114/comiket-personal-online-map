# Venue 后续三项 · 测试计划与记录

[需求](requirements.md) · [设计](design.md) · [路线图](roadmap.md)

## 测试计划

| 层 | 命令 | 覆盖 |
| --- | --- | --- |
| Python 全量 | `python3 -m unittest discover -s tests -p 'test_*.py'` | 317 项（含本单 12 项）；装 PyMuPDF 与未装两种环境各一次 |
| JS 语法 | `node --check static/core/*.js static/app.js ...` | 新增镜像函数与只读面板 |
| 同构 parity | `node tests/test_js_router_parity.js` | M13 路网 11 对路径 / 9 站 |
| 离线编辑器 | `node tests/test_m20_route_editor.js` | 入口/出口/锁/权重/改日 |
| 门禁 | `python3 scripts/agent_guard.py check-branch / check-privacy / check-spec specs/venue-followups` | 分支、隐私、Spec 四件套 |
| 提审自检 | `python3 scripts/agent_guard.py run-tests` + `check-submit docs/reviews/phase-venue-followups-review.md` | 双 PyMuPDF 环境记账、分支/基线/范围门禁（AGENTS.md 4.6） |
| 范围 | `~/comiket-dashboard/scopes.json` + `merge_main.py` 模拟 | scope 越界与公共文件 120 行上限 |

## 新增回归用例（`tests/test_venue_followups.py`）

- **门位与迁移**：生产配置无顶层 `entrances`/`default_entries`；三天 `day_start_doors` 11 门；`default_entry_id` 为 `E1a`/`E1a`/`E7a`；7 个旧 ID 映射；`__proto__` / `constructor` 拒绝；`route_plans` 保存 `e1_wall` 后读取得到 `E1a` 且落盘已更新；Markdown 使用新门位标签。
- **账号持久化**：`/api/venue/choices` 登录 401、两账号隔离、按 `event_code` 分组、6 组非法 body 400、POST 触发备份；离线 Provider 使用 `venue_choices:<event>` 键。
- **通行规则**：合成 6 节点线性通道 + 绕行路；`one_way` 反向 102→119 m、`closed` 双向 119 m；`active_passage_rules` 的 `days`/`windows`/`status`/`event_code`/`map_id` 作用域；Python 与 JS 在 `activePassageRules`、`findCorridorPath`、`travelCost`、`planRoute` 完全一致；导出 Markdown 随规则变化；C109 空规则不改变结果。
- **只读面板**：源码守卫断言 `.hall-rules`、「只读」、转义与无规则写入接口；`static/hall_entrances.css` 有对应样式。

## 实测记录（2026-12-19，特性分支 + `test/integration`）

提审前已 `git rebase origin/main` 到最新基线 `ba9b23d`（含 `phase-m17-p1`、`phase-chore-submit-check`、`phase-fix-perf-benchmark-ci-only`），无冲突；特性分支最终提交 **`760a84935eed6232c45af5e2c83f7b53086b0dd7`**（评审单 `reviewed_commit`）。`run-tests` 双环境通过记录按该提交记账。

| 命令 | 特性分支结果 | `test/integration` 结果 |
| --- | --- | --- |
| `python3 -m unittest discover -s tests -p 'test_*.py'`（PyMuPDF 已装） | **317 项通过，跳过 1，0 失败** | **341 项通过，跳过 1，0 失败** |
| `PYTHONPATH=/tmp/nofitz python3 -m unittest discover -s tests -p 'test_*.py'`（模拟未装 PyMuPDF） | **317 项通过，跳过 9，0 失败** | **341 项通过，跳过 9，0 失败** |
| `python3 scripts/agent_guard.py run-tests`（双环境 + node 检查） | 通过 | — |

未装 PyMuPDF 用抛出 `ImportError` 的 `fitz.py` 影子模块模拟；8 个 PDF 实测与 1 个环境项按 `skipUnless` 跳过。`test/integration` 的 341 项含 M22、M20 P3、M23、M17 等同期分支回归。以下检查在特性分支与 `test/integration` 均通过。

| 命令 | 结果 | 说明 |
| --- | --- | --- |
| `node --check`（7 个改动的 JS 核心 + `static/app.js`） | 通过 | 语法与 CSP 静态检查 |
| `node tests/test_js_router_parity.js` | `M13_JS_PARITY_OK:pairs=11:steps=9:meters=2159` | 11 对路网路径、9 站、2159 m |
| `node tests/test_m20_route_editor.js`（带合成摊位样本） | 通过 | 离线编辑器入口/出口/锁/权重/改日 |
| `python3 scripts/agent_guard.py check-branch` | `[agent_guard] OK (check-branch)` | 不在受保护主分支 |
| `python3 scripts/agent_guard.py check-privacy` | `[agent_guard] OK (check-privacy)` | 无个人邮箱/密钥/线上地址 |
| `python3 scripts/agent_guard.py check-spec specs/venue-followups` | `[agent_guard] OK (check-spec)` | 四件套齐全 |
| `git diff --check` | 通过 | 无空白/冲突标记问题 |
| 范围门禁模拟（`scopes.json`） | 31 个改动文件无越界；3 个跨范围文件登记 `scope_exempt` | `backend/route_plan.py`、`static/core/data_provider.js`、`static/core/route_plan.js` |
| 公共文件 120 行门禁 | `backend/db.py` 51 行、`backend/server.py` 46 行、`static/app.js` 8 行 | 均远低于 120 行；逻辑均在 venue 模块内 |

### 回归修复记录

- 顶层 `entrances` 移除后，历史用例改用 `tests/fixtures/event_config_legacy.json`（旧配置基线）或 `day_start_doors`；黄金向量入口 ID 经 `normalize_entry_id` / `default_entry_id` 归一化到新门位，Python/JS 对照恢复一致。
- `test_m20_route_editor.js` 改用生产配置并从 `hall_entrances.doors` 取合成门，`checkDayMoves` 入口改为 `E1a`，与 Python `read_route` 的新默认起点对齐。
- `static/core/coords.js` 的 `pyRound` 在 `ndigits=0` 时改为精确二进制平局判断；此前 55.49999999999999 被 1e-12 容差误判为 55.5，导致 Python 总步行分钟数 55 / JS 56。
- `plan_route` 保留 `configured_entry`，GPS 临时起点接管 `entry` 后仍能正确清理到访键，避免「到访已失效」。
- JS 起点查表改用 `hasOwnProperty` 自有键判断，修复 `__proto__` / `constructor` 原型键被误当成合法入口。
