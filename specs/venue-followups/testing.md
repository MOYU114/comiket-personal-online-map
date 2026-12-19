# Venue 后续三项 · 测试计划与记录

[需求](requirements.md) · [设计](design.md) · [路线图](roadmap.md)

## 测试计划

| 层 | 命令 | 覆盖 |
| --- | --- | --- |
| Python 全量 | `python3 -m unittest discover -s tests -p 'test_*.py'` | 按特性提交统计（Venue 专项 20 项）；装 PyMuPDF 与未装两种环境各一次 |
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

## 历史 R1/R2 复测（仅特性分支）

基线 `2c0cebc2a9`，当轮特性提交 `3d9571c`。`python3 -m unittest discover -s tests` 等价的 unittest discover，第二轮在解释器中禁用 fitz 和 pymupdf。总数含跳过。

已安装 PyMuPDF：总数 329，通过 328，跳过 1，失败 0；模拟缺失：总数 329，通过 320，跳过 9，失败 0。

Venue 14/14；新增两个 Provider 回归，真实 C109 配置，Web 网络失败后读取快照、Android 使用内存 SQLite。断言第 3 天默认、旧 ID、手选门位、无效门位及旧字段零读取。JS parity：11 对、9 站、2159 m。`agent_guard.py run-tests --jobs 2` 按提交记账。集成结果仅在集成工作树另列。

### 回归修复记录

- 顶层 `entrances` 移除后，历史用例改用 `tests/fixtures/event_config_legacy.json`（旧配置基线）或 `day_start_doors`；黄金向量入口 ID 经 `normalize_entry_id` / `default_entry_id` 归一化到新门位，Python/JS 对照恢复一致。
- `test_m20_route_editor.js` 改用生产配置并从 `hall_entrances.doors` 取合成门，`checkDayMoves` 入口改为 `E1a`，与 Python `read_route` 的新默认起点对齐。
- `static/core/coords.js` 的 `pyRound` 在 `ndigits=0` 时改为精确二进制平局判断；此前 55.49999999999999 被 1e-12 容差误判为 55.5，导致 Python 总步行分钟数 55 / JS 56。
- `plan_route` 保留 `configured_entry`，GPS 临时起点接管 `entry` 后仍能正确清理到访键，避免「到访已失效」。
- JS 起点查表改用 `hasOwnProperty` 自有键判断，修复 `__proto__` / `constructor` 原型键被误当成合法入口。

## 第三轮 R3/R4 · 特性分支

R3：确认版 E1a、revision 5 临时换 W2a，检查 context_changed、重读和失败不落盘；旧 ID 同时存在时只迁移原值。R4：本地变更版本保护、队列快照与会话复核，覆盖迟到回读、连续写入、切换账号、切回原账号、空远端首次上推。

`python3 -m unittest tests.test_venue_followups` 20/20；JS parity 11 对、9 站、2159 m。全量 unittest discover（模拟缺失时屏蔽 fitz、pymupdf）：安装 PyMuPDF：共 335，通过 334，跳过 1，失败 0；模拟缺失：共 335，通过 326，跳过 9，失败 0。`python3 scripts/agent_guard.py run-tests --jobs 3` 按提交记账。

### 第三轮提交对照

特性提交 `d9143fcb41d17f896cce7c805b7dd82444e115df`（基线 `2c0cebc2a9`）：安装 PyMuPDF：共 335，通过 334，跳过 1，失败 0；模拟缺失：共 335，通过 326，跳过 9，失败 0。Venue 20/20；JS parity 11 对、9 站、2159 m。

仅集成回归（`a7001ebd03` 合入该特性提交，单独计数）：安装 PyMuPDF：共 349，通过 348，跳过 1，失败 0；模拟缺失：共 349，通过 340，跳过 9，失败 0。
