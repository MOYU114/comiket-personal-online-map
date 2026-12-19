---
phase: phase-plan-m21
specs:
  - specs/m21-booth-selector
branch: chore/plan-m21-booth-selector
reviewed_commit: 42d1382d6b69249b743fd0b2808184e8af8c2692
round: 1
status: APPROVED_TERMINATE
tests_synced: true
spec_partial: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T12:13:39+08:00
---

# M21 · 展位填写、切日定位和历史配置回填的规划评审

[Issue #2](https://github.com/MOYU114/comiket-personal-online-map/issues/2) 的方案已确认。规划分支 `chore/plan-m21-booth-selector` 从 `7fe7655` 切出，仅改动 Spec 索引、四件套和手机线框。无应用代码、迁移或发布变更。规划合入后保留活动目录，实现另单提审。

## 请重点核对

- [需求](../../specs/m21-booth-selector/requirements.md) 与 [手机流程](../../specs/m21-booth-selector/design/mobile-flow.md) 中六个入口是否都能回到一级草稿，二级确认、取消及日文字符选择是否清楚。
- [设计](../../specs/m21-booth-selector/design.md) 是否覆盖只改日期、同图跨馆、换半桌及迟到响应。核对按用户与届次隔离、参展日与完整展位查重、保留稳定 ID、唯一匹配回填、占用冲突和并发保护。
- [开发顺序](../../specs/m21-booth-selector/roadmap.md) 与 [验证计划](../../specs/m21-booth-selector/testing.md) 是否覆盖 AC1–AC8。既有实现草稿须逐项对照，未执行的功能用例保持待验收。

## 实测范围

- `python3 -m unittest discover -s tests -v` 在基线 `7fe7655` 与规划正文 `ca3c5e0` 各通过 162 项，集成基线 `9d9f58f` 合入正文后在 `5283b2e` 通过 165 项。规划分支最后一笔提交仅同步测试记录。
- 分支、Spec、隐私与空白检查通过。核对 17 个模块内相对链接、6 个入口、6 项开发任务、8 条验收标准和 19 个待执行场景。
- 现有解析器在显式馆号与格表不一致、企业馆号回传时存在偏差。样例已写入 T03、T04。T01–T19 均留待实现后验证。

### Round 1 · Claude 审查（2026-12-19）

审核基线: 42d1382d6b69249b743fd0b2808184e8af8c2692

结论：**APPROVED_TERMINATE**（计划书，可合入。`spec_partial: true`，合入后规格保留在 `specs/`，不归档）。

**核对内容**
- **范围**：只新增 `specs/m21-booth-selector/` 五份文档和 `specs/README.md` 一行，无应用代码。与当前 main `9828032` 合并无冲突。
- **现状描述属实**：我用 main 上的 `static/core/coords.js` 与 C109 格表独立复算。
  - 東1 共 12 个区块；`東１ カ４Ａ` 规范为 `東1 カ-04a`；`東7 A-10b` 精确命中。
  - `東1 ア-46a` 被解析为東2；`西4 No.1234` 显示串仍是西4，但馆号返回西3。T03、T04 抓的这两个现有偏差是真的。
  - `backend/db.py` 现有“同日同账号自动更新”（第 610 行）和 `force_new` 路径存在，与 AC4“仅同名同账号只提示”相冲突。设计里已要求回归，方向正确。
- **完整性**：六个入口、AC1–AC8、六步开发顺序与 T01–T19 一一对应。查重按“用户 + 届次 + 参展日 + 完整展位”判定，且明确 A、B、AB、未标注的重叠规则；保留原 ID、不自动合并或删除旧重复。这几条是本单最容易做错的地方，写得清楚。
- **安全与隐私**：样例全部为虚构（示例画师、画师甲乙）。要求 `escapeHtml`、链接仅 HTTP(S)、无内联事件、跨用户不可见。`check-privacy` 通过。

**非阻塞建议（实现时处理）**
1. **届次隔离别扩大范围**：`booths` 表目前没有届次列。现阶段只有 C109，建议实现时先把“当前库 = 当前届”写成明确前提并加断言；真正的多届存储等需要时另开单，不要在 M21 里顺带做数据迁移。
2. **版本号需要迁移**：并发保护要求“不能只依赖秒级时间”，意味着要给 `booths` 加版本列。实现单要写迁移和旧库兼容测试，并同步 `docs/api.md` 的 409 响应。
3. **与 M20 的交界**：M21 保存后会刷新路线；M20 要求“确认版路线”不被外部改动静默改掉。两单谁先实现，后实现的一方需要补一条联合用例：跨日移动已固定路线里的摊位时如何处理。
4. **分批交付**：六步工作量较大，建议第 1～3 步（展位模型、表单、查重写入）作为首批提审，地图联动和整单回填作为第二批，均标 `spec_partial: true`。
5. frontmatter 的 `branch` 原写为 `test/integration`，已改为实际规划分支 `chore/plan-m21-booth-selector`。合入脚本按提交号合并，不受影响。

#### 合入说明（给 jing）
- **改了什么**：只合入 M21 的计划书（Issue #2）。内容是添加摊位改成两级：一级填整单；点“展馆与展位号”进二级，用按钮选馆、假名和号码，不用日文输入法。改日期或展位后，地图会自动跳到那一天、那张桌。如果这个位置已经添加过，会自动带回原来的优先级、预算等配置，保存时更新原记录，不会重复添加。
- **为什么**：现在手机上改展位要打日文，改了日期地图不跟着动，同一摊位还可能重复添加。
- **影响范围**：只有文档，**不需要部署**（看板仍会触发一次部署，不影响功能）。
- **风险**：无。实现另开单提审。
- **测试**：现有 165 个测试照常通过；M21 的 19 个验收用例等实现后再跑。
- **合入后要做的**：让 Astra 按计划开始实现，建议先交第 1～3 步。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 12:13（看板按钮）
jing 于 2026-12-19 12:13 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
