---
phase: phase-plan-manual-import
specs:
  - specs/m18-manual-paste-import
  - specs/m14-circle-csv-import
  - specs/m15-map-first-editing
  - specs/m16-heat-weight-settings
  - specs/m19-skill-following-batch
branch: test/integration
reviewed_commit: 04f19c4
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: jing
implementer: claude
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:15:00+08:00
---

# Phase Plan-Manual-Import 评审单（手动导入为主的需求重整，纯文档）

> 本单由 Claude 按 jing 2026-12-19 的拍板整理，**Claude 不自审**，由 jing 直接确认。取代 `phase-plan-m14-m16`（该单的 R1 真实账号问题已在本单修正）。

## 提审范围（分支 `chore/plan-manual-import-specs` `04f19c4`，基于最新 `main`）
1. **新增 M18 `m18-manual-paste-import`**（取代 `fix-x-parse-booth`）：解析规则修复 + 「添加摊位」里的粘贴识别框和识别结果卡片（P0）；安卓「分享到本网站」与 iPhone 快捷指令（P1）；链接抓取降级为可选并给出明确报错（P1）；浏览器本地图片识别（P2）。只用虚构样例。
2. **M15**：标明地图点选添加是兜底入口（P0），与 M18 打通（认不出展位 → 去地图点）。
3. **M16**：标明默认不依赖 X 数据，用户只需点热度档位；roadmap 补充同步 Skill 列头。
4. **M14**：内容不变，排第 4。
5. **新增 M19 `m19-skill-following-batch`**：AI 调研 Skill 改版——不问用户；脚本读取关注列表文字 → M18 规则筛选 → 只对少数难例用 AI；默认慢速限量（滚动 3–6 秒、主页 8–15 秒、每 20 个停 1–2 分钟、上限 2,000 / 150），遇到限流立即停止。
6. **M14**：明确扩展现有「📤 导入 CSV」弹窗，与 M10 AI 调研 CSV 共用入口、自动识别文件类型。
7. `specs/README.md` 登记顺序：M18 → M15 → M16 → M19 → M14。

## 测试同步摘要
- 纯文档；`agent_guard.py check-spec`（4 个目录）OK，`check-privacy` OK，全仓无真实画师账号。

---

## Claude 评审意见区

<!-- 本单作者为 Claude，由 jing 直接确认；jing 同意后 Claude 将状态改为 APPROVED_TERMINATE 并写合入说明 -->
