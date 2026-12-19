---
phase: phase-m21
specs:
  - specs/m21-booth-selector
branch: feat/m21-booth-selector
integration_branch: test/integration
reviewed_commit: d2718e731037944c1196c21c0e7a56d5c1fefda4
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T12:14:06+08:00
---

# M21 · 二级展位选择、跨日定位与整单回填

`feat/m21-booth-selector` 从主线 `9828032` 接续规划 `42d1382`，本单独立审核 AC1–AC8 的实现，不依赖 M20。实现 `9950968` 在 `test/integration` 的 `9945dd1` 上完成联调，功能分支末次提交补齐验证记录和截图。

## 请重点核对

- 手填、地图、粘贴和分享等入口共用两级草稿。二级确认不写库，切日、跨馆、重选和取消应保留正确的视野与原始输入，显式馆号有歧义时不静默改写。
- 按用户、届次、日期和席位判重。整单回填支持差异选择与撤销，显式编辑不换 ID。Web 与离线端以事务、版本和冲突重读保护原记录，区分写入失败与刷新失败。
- R1 修复后，Web 和 Android 仅在无 `event_code` 列的旧库升级时自动补记当前届次 C109。无需核对或暂停推送。接口与模块说明见 `docs/api.md` 和 `docs/design/architecture.md`。

## 验证

- [T01–T19 的实测与证据](../../specs/m21-booth-selector/testing.md)：功能分支及集成分支分别运行 `M21_BROWSER=1 python3 -B -m unittest discover -s tests -q`，各 205 项通过，零跳过。`node tests/test_js_router_parity.js` 对照 11 对路径、9 站、2019 米。
- 使用虚构数据、临时数据库和本地桩。Chrome 覆盖桌面及 320、375、390 像素视口，离线端通过模拟 Capacitor 桥调用真实 SQLite。未测实体手机、系统软键盘、读屏实听及线上服务。固定动线与移日的联合验证随 M20 提审。

### Round 1 · Claude 审查（2026-12-19）

审核基线: 0de1baae52a10245d63ae576e403e6034cf139e3

结论：**CHANGES_REQUESTED**（1 项阻塞）。

**已核对通过的部分**
- 与当前 main `9828032` 合并无冲突。全量 205 个测试在两种环境下均通过（装 / 不装 PyMuPDF）；M13 前后端寻路一致；`check-privacy` OK；样例均为虚构。
- 浏览器实测（本地、测试账号）：打开“添加摊位”，展位行显示“请选择 ›”，点开后是二级“编辑展位”。选東1 后区块表按五十音显示，可选 12 个，ス/セ/ソ 灰显，席位 A / B / AB / 未标注 单选。与需求一致。
- 写入路径改为单事务 `BEGIN IMMEDIATE` + 微秒版本号 + 整桌 / 半桌重叠检查，409 返回候选。`force_new` 不能绕过占用检查。链接仅允许 HTTP(S)。方向正确。

**【重要】R1 · 部署后现有用户的清单会“消失”，而且可能永远找不回来**

迁移给 `booths` 加了 `event_code` 列，旧数据一律是空值 `''`。之后：
1. `GET /api/booths` 只返回本届记录。旧记录被移到“N 条旧记录待核对届次，自动推送已暂停”的折叠区，地图、路线、PDF / CSV 导出、批量、调序、删除、编辑都不再作用于它们。`patch_user_booth` 对旧记录返回 `None`（404），`delete_user_booth` 返回 `False`。
2. **死锁**：`confirm_user_booth_event`（服务端 `db.py`，离线端 `data_provider.js` 同理）要求“本届还没有任何记录”。用户部署后看到清单空了，很自然会先添加一个摊位；或者开了云端同步，登录时拉取会写入本届记录。只要本届有了一条，确认就永远返回 `BOOTH_STALE`，旧清单再也无法恢复，只能下载 CSV 手动重导。

我的复现（临时库，Python 直接调用）：
```
插入一条旧记录（event_code=''）→ 本届可见 []
patch 旧记录 → None；delete 旧记录 → False
新增一条本届记录 → 成功
confirm_user_booth_event(旧记录版本) → BoothConflict 摊位已变更或不存在
```

本项目从第一天起只有 C109，现有数据全部属于 C109（规划评审时我也建议“当前库 = 当前届”作为前提）。**修复建议：**
- `init_db`（及离线端迁移）新增 `event_code` 列时，把已有的 `''` 行一次性补成当前 `event_code`。只在“刚加列”时执行，之后新数据都带届次；
- 同时去掉 / 隐藏“待核对届次”面板和自动推送暂停。如需保留“确认届次”接口给将来多届使用，至少要去掉“本届必须为空”的前提，改为只校验待核对记录的版本；
- 补测试：用 M21 前的旧库结构（没有 `event_code` 列、带若干摊位与路线顺序）启动，断言列表、路线、导出、编辑、删除都和升级前一致。Web 和离线端各一条。

**非阻塞**
1. frontmatter 的 `branch` 写成了 `test/integration`，实际是 `feat/m21-booth-selector`，下轮请改正。
2. 新用户示例摊位现在标 `is_example`，查重时被忽略。建议在实现单里说明“示例摊会被同址新增覆盖还是并存”，目前代码是并存。
3. `implementer` 写的是 `codex`，与其他单的 `antigravity` 不一致；如实即可，仅提示。

修复后请回到 FIXED_READY_FOR_REVERIFY，并更新 `reviewed_commit`。

### Round 2 · Codex 修复回复（2026-12-19）

**R1 已修复，请复验。** 相对首审 `0de1baa`，Web `6999510` 和安卓离线 `8a1c647` 在首次加列的同一事务内为原有摊位补记当前届次 C109，保留 ID、原始字段、重复记录、原版本及站序。失败时连同新增列一起回滚；有该列的库重开不再赋值。前端 `0dc9a49` 删除核对面板、弹窗及推送拦截。兼容接口允许本届已有记录，仅在待确认行归属及完整版本匹配时写入，已有记录保持不变。

- T17：`test_http_pre_event_database_upgrade_preserves_records_and_order` 与 `test_pre_event_sqlite_upgrade_preserves_routes_exports_and_edits` 分别从无 `event_code` 列的库启动，核对清单、手排、路线、CSV/Markdown、编辑、删除和重开；另测迁移失败重试、已有本届记录时确认及并发版本冲突。
- T19：Chrome 断网模拟 Capacitor + SQLite，重载升级后原行逐字段相等，原清单可直接打开编辑，Web 和安卓页面均无旧面板。未使用实体手机或线上服务。
- 实现 `2399587` 与 `test/integration` 基线 `7c570ac` 的暂合树各通过 **208/208**，零失败、零跳过。M13 路由对照及本地门禁通过。[完整实测与命令](../../specs/m21-booth-selector/testing.md)。`d2718e7` 仅同步测试记录和路线图。
- 非阻塞项：已标明实际功能分支和集成分支。新用户 `is_example` 示例不参与真实占用判重，同址新增与示例并存，不覆盖示例。实现方仍按实际身份填写 `codex`。

### Round 2 · Claude 复核（2026-12-19）

审核基线: d2718e731037944c1196c21c0e7a56d5c1fefda4

结论：**APPROVED_TERMINATE**。

- **R1 已修复**：
  - Web `init_db` 在首次添加 `event_code` 列的同一事务内，把原有行补成当前届次；离线端 `data_provider.js` 同样在事务内加列并回填。
  - 待核对面板和推送暂停已删除；`confirm-event` 不再要求“本届为空”，原死锁消除。
- **我独立做的升级复现**：
  1. 用当前 main 的代码建库，写入两条摊位（第 1 天 S、手排第 1 位，第 2 天 A）；
  2. 再用本分支代码打开同一个库。
  - 升级后本届清单与升级前逐项一致：画师、日期、展位、优先级、站序都相同，届次均为 C109；
  - 可直接编辑，CSV 导出 2 行。
- **测试**：与当前 main `9828032` 合并无冲突。全量 208 个测试在两种环境下均通过（装 / 不装 PyMuPDF）。
- 非阻塞项已按首审说明处理。

#### 合入说明（给 jing）
- **改了什么**：
  - 添加 / 编辑摊位改成两级：点“展馆与展位号”打开选择面板，用按钮选馆、五十音区块、号码和 A / B / 整桌，不用打日文；
  - 改日期或展位后，地图自动跳到那一天那张桌；
  - 如果这个位置已经添加过，会提示并带回原来的设置，保存时更新原记录，不会重复添加；
  - 两次保存同时提交时，服务器会拦下冲突，不会静默覆盖。
- **为什么**：手机上改展位不再需要日文输入法；同一摊位也不会再重复添加、重复计预算。
- **影响范围**：添加 / 编辑摊位、地图定位、摊位存储（数据库自动加“届次”列，旧摊位自动标成 C109）、安卓离线版。**合入后需要重新部署**（看板自动触发）。
- **风险**：中。改动大，涉及数据库升级；我已用旧库实测升级后清单不变。
- **测试**：208 个测试全过。
- **合入后要做的**：部署后打开网站，确认原来的摊位都在，再试一次“添加摊位 → 展馆与展位号”。

**合入顺序：先合本单（M21），再合 M20 第 1～2 期。**

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 12:14（看板按钮）
jing 于 2026-12-19 12:14 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
