---
phase: phase-m25
scope: import
specs:
  - specs/m25-catalog-paste
branch: feat/m25-catalog-paste
reviewed_commit: 7bf1470b95b5dd26e260331adb1575890809fd45
round: 1
status: CHANGES_REQUESTED
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T21:45:00+08:00
---

## 变更摘要
- 新增 Comiket Web カタログ复制文本识别，支持标签字段、circle.ms 链接、曜日映射及 booth_cells 精确展位。
- 新增 `parseBoothTextMany` / `parse_booth_text_many` 多社团解析 API；单条入口保持兼容并回退旧通用解析。
- 空字段保留给现有确认表修改，未加入联网抓取、AI 或热度猜测。
- Python/JS 同构测试覆盖 KS' Works、多社团、缺执笔者、馆区块编号、无半格与空行过滤。

## 验证
- `python tests/test_m18_manual_paste_import.py`：10/10 通过。
- `python scripts/agent_guard.py run-tests`：with/without pymupdf 两套均通过，40 个测试模块。
- 评审基线为特性分支最新实现提交 `c4f0019`；未操作 main。

## Claude 评审意见区

### Round 1 · Claude 审查（2026-12-19，基线 `7bf1470`，代码与分支头 `7d14c4f` 相同）

范围：按 jing 要求只审代码逻辑，测试由开发与 CI 负责；本轮仅本地跑了 `tests/test_m18_manual_paste_import.py`（10/10）和若干探针输入。

已确认无问题：
- 曜日映射：`_day` 按 `event_config.days[].date` 算星期，C109 为 2026-12-29（火）/30（水）/31（木），`火曜日`→第 1 天正确，不是写死。
- 东馆编号：`東ケ30ab`→`東1 ケ-30ab`；`東ア01/40/70` 按编号分别落到 東1/東2/東3；`東A01a`→`東7 A-01a`；不在格库的块（如 `西れ`）留空并给警告。
- 单条入口兼容：非 Web Catalog 文本走旧解析不变；不联网、不抓链接、不猜热度。

需修改：

- **R1（阻塞，Py/JS 不同构 + JS 错配）**：Python `BOOTH` 加了 `南`，JS `BOOTH_RE` 没加。`木曜日 南い03` 在 Python 得到 booth=None + 警告（正确，C109 格库没有南馆），在 JS 被静默识别成 `西2 い-03`（错误展位，用户不会被提示）。修复：JS 正则同步加 `南`；`test_m25_catalog_many_and_missing_artist` 目前只跑 Python，需对 `parseBoothTextMany` 也跑 JS 并断言两边相等、南馆 booth 为空。
- **R2（阻塞，全角回退）**：Web Catalog 分支没有对配置行做 `normalize_booth_text` / `normalizeBoothText`，旧解析是做的。`水曜日 東Ａ０１ａ`、`東ケ３０ａｂ` 这类全角文本旧路径能识别，走新路径后变成空。修复：在 `_parse_catalog_block` / `parseCatalogBlock` 解析 `配置情報` 候选行前先规范化（两端同样处理），补一条全角用例。
- **R3（多社团切分）**：两个社团之间没有空行时，下一个社团名会被并进上一块的末尾，新块从 `サークルの詳細へ` 开始，导致第二个社团 `circle="サークルの詳細へ"`。探针：`Alpha…執筆者名\nA\nBeta\nサークルの詳細へ\n…`。修复：遇到 `サークルの詳細へ` 切块时，把 current 的最后一行（社团名）移到新块开头；两端同步，并补无空行连贴用例。
- **R4（执笔者为空时误取）**：`執筆者名` 下面没有值时，向后跳过 `登録状況`/`お気に入り登録` 继续找，结果把 `NEW告知画像` 当成画师。应改为：紧随的有效行若是已知标签（或 `NEW告知画像`、`頒布物…` 这类页面项）就停止，artist 留空。补用例。
- **R5（CI）**：分支头 `7d14c4f` 的 CI `verify (without-pymupdf)` 为 failure（Full Test Suite 步骤，`COMIKET_PERF_STRICT=1`），`with-pymupdf` 为 success；main 当前全绿。日志需登录才能看，请开发确认是 M25 引起还是性能抖动，修好或重跑至全绿再提复审。
- **R6（小，文档）**：评审单正文写基线 `c4f0019`、testing.md 写实现提交 `d83b1c7fba`，与 frontmatter `reviewed_commit` 和实际提交 `2733a14` 不一致；复审时统一。roadmap.md 勾选状态也未更新。

结论：CHANGES_REQUESTED。修完 R1–R5 后改为 `FIXED_READY_FOR_REVERIFY` 并更新 `reviewed_commit`。
