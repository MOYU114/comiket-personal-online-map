---
phase: phase-m25
scope: import
specs:
  - specs/m25-catalog-paste
scope_exempt:
  - backend/coords.py: 统一南馆坐标规范化，与 parser 的南馆正则同步
  - static/core/coords.js: 统一南馆坐标规范化，与 parser 的南馆正则同步
branch: feat/m25-catalog-paste
reviewed_commit: be86ad1752fc53a3a9be6d4d328ca383540cf2bd
round: 3
status: FIXED_READY_FOR_REVERIFY
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T22:50:00+08:00
---

## 变更摘要
- 新增 Comiket Web カタログ复制文本识别，支持标签字段、circle.ms 链接、曜日映射及 booth_cells 精确展位。
- 新增 `parseBoothTextMany` / `parse_booth_text_many` 多社团解析 API；单条入口保持兼容并回退旧通用解析。
- 空字段保留给现有确认表修改，未加入联网抓取、AI 或热度猜测。
- Python/JS 同构测试覆盖 KS' Works、多社团、缺执笔者、馆区块编号、无半格与空行过滤。

## 验证
- `python tests/test_m18_manual_paste_import.py`：11/11 通过。
- `python scripts/agent_guard.py run-tests`：with/without pymupdf 两套均通过，40 个测试模块。
- Round 2 修复提交：`298f873`；reviewed_commit 绑定为当前复审基线前的实现提交。
- 未操作 main，未修改 supervisor_signoff。

## Round 2 修复回复
- R1：JS BOOTH_RE/坐标规范同步加入南馆；多社团测试增加 JS `parseBoothTextMany` parity，并断言南馆在当前 C109 格库中保持空值。
- R2：Python/JS 在配置候选行进入摊位解析前统一调用 normalize；新增全角配置回归。
- R3：无空行遇到下一 `サークルの詳細へ` 时将前块末行社团名移到新块开头；新增无空行连贴回归。
- R4：執筆者名后遇到页面标签项立即停止，artist 保持空；新增 `NEW告知画像`/頒布物回归。
- R5：重新运行两套 agent_guard 测试，with/without-pymupdf 均通过 40 个测试模块；未发现代码级失败。
- R6：统一 testing.md、roadmap 与本评审单的 Round 2 记录和提交基线。

#### 功能截图

![mobile-375 真实应用 KS' Works 识别结果](screenshots/phase-m25/mobile-375-real-app.png)

![desktop-1440 真实应用 KS' Works 识别结果](screenshots/phase-m25/desktop-1440-real-app.png)

![mobile-375 真实应用展位待修正状态](screenshots/phase-m25/mobile-375-real-app-unknown.png)

![desktop-1440 真实应用展位待修正状态](screenshots/phase-m25/desktop-1440-real-app-unknown.png)

- `mobile-375-real-app.png`：真实添加摊位→粘贴识别入口中，KS' Works 自动填入确认表，字段来源提示可见。
- `desktop-1440-real-app.png`：真实应用桌面端显示 KS' Works 的社团名、日期、展位、画师及字段来源。
- `mobile-375-real-app-unknown.png`：真实应用移动端粘贴「木曜日 南い03」后展位留空，并显示「请确认展馆或展位」警告。
- `desktop-1440-real-app-unknown.png`：真实应用桌面端展示同一展位待用户修正状态。
- 多社团批量解析 API 已完成，但本期没有接入独立的批量确认 UI，仍通过现有确认表逐条处理。
