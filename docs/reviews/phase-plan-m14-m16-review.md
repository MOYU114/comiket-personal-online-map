---
phase: phase-plan-m14-m16
specs:
  - specs/fix-x-parse-booth
  - specs/m14-circle-csv-import
  - specs/m15-map-first-editing
  - specs/m16-heat-weight-settings
branch: test/integration
reviewed_commit: 678046707e0db0d748f1c526e97602a15bfc6ea7
round: 1
status: CHANGES_REQUESTED
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:10:00+08:00
---

# Phase Plan-M14–M16 评审单（新需求 Spec 规划，纯文档）

## 提审范围（分支 `chore/plan-m14-m16-specs` `6780467`，基于 `main` `5a44151`）
jing 2026-12-18 提出的需求，整理为 4 份 Spec 四件套，并在 `specs/README.md` 登记：
1. **`fix-x-parse-booth`**：展位识别支持 `東1【ア31ab】`、`東１ホール ア31ab` 等写法，社团名支持 `「X」は、…に配置`，抓取失败分类报错（fxtwitter 看不到敏感账号时明确提示）。
2. **M14 `m14-circle-csv-import`**：兼容 Comiket カタログ チェックリスト CSV（字段依据官方公开仕様書），自动换算日期/展位/a·b/优先级，导入预览可改，无 X 账号可手动添加。
3. **M15 `m15-map-first-editing`**：地图为主的编辑（显示摊位格开关、点地图添加、地图卡片完成全部常用操作、框选批量），依赖 M12。
4. **M16 `m16-heat-weight-settings`**：规划权重可在设置里调，单个画师可手动定热度/档位，缺省值按归一化子分数取同日平均补齐（可选中位数 / 旧逻辑）。

建议实现顺序：fix-x-parse-booth → M14 → M16 → M15。

## 测试同步摘要
- 纯文档改动；`agent_guard.py check-spec` 4 个目录均 OK，`check-privacy` OK。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-19）

审核基线: 678046707e0db0d748f1c526e97602a15bfc6ea7

结论：**CHANGES_REQUESTED**（1 条重要、1 条次要；需求本身写得清楚，可以开工）。

- **R1【重要】`specs/fix-x-parse-booth/requirements.md:4-5`、`testing.md` TX-1/TX-2 写入了真实 X 账号** — 第 4 行写了真实的 `@` 账号，第 5 行和测试用例里写了该画师的真实昵称原文与真实社团名。AGENTS.md 第 5 节明确禁止在公开的 Spec/测试里写真实 X 账号；仓库是公开的，实现阶段这些原文还会被复制进单元测试。**修法**：账号换成 `@sample_artist_x`；昵称与推文样例保留同样的“格式难点”（`【】`、全角数字、`ホール`/`地区`、`「X」は、…に配置`），但换成虚构的名字和社团名（如 `サンプル🐾C109 1日目(火)東1【ア31ab】`、`サークル「サンプル堂」は、火曜日 東地区 東１ホール ア31ab に配置されました。`），验收标准同步改。
- **R2【次要】与最新 main 的 `specs/README.md` 冲突** — main 在本单之后合入了 CI 修复（新增 Hotfix 一行）和隐去地址（改了表格），我在最新 main `6dbe5f5` 上演练合并本单，`specs/README.md` 冲突，看板合入会失败。修 R1 时请把分支同步到最新 main，两边的行都保留。

非阻塞建议（实现时注意，不必改 Spec 也可）：
1. M16 给摊位加 `heat_override`、`popularity_preset` 两列会改变 `CSV_FIELDS`；M10 的 `tests/test_m10_skill_import.py` 断言 Skill 列头与 `CSV_FIELDS` 一致，所以 `docs/skills/comiket-x-research/SKILL.md` 也要同步加列，roadmap 里可以写一句。
2. M16 默认缺省策略改为 `mean`，已有用户的“实战热度优先”排序会变化（这是有意的）；合入说明里要讲清楚。
3. M14 `UnKnown` 记录要导入为“待补展位”，现有表和路线规划对空展位号的处理需要实现时确认（不能进路线、不能在地图上画点）。
4. M15 设计第 4 节“M12 若尚未合入”已过时（M12 已在 main），可删。
5. M14 引用的仕様書链接是官方公开页面，字段编号我核对过与文中一致；第 23 列以后按“只收链接”宽松处理是稳妥的。

测试：纯文档；`check-privacy` OK（真实账号不在门禁扫描范围内，所以门禁没拦住）。

> 2026-12-19 · Claude：按 jing 拍板，本单已由 `phase-plan-manual-import-review.md`（分支 `chore/plan-manual-import-specs`）取代，R1/R2 在新单中处理。本单不再合入，`chore/plan-m14-m16-specs` 分支可删除。
