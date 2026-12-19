---
phase: phase-m19
specs:
  - specs/m19-skill-following-batch
branch: feat/m19-skill-following-batch
reviewed_commit: 46e294c45cd5f4795143d1c9d7c17132223cb233
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
spec_partial: false
docs_exempt: ""
release_revision: ""
release_url: ""
updated_at: 2026-12-19T09:06:28+08:00
---

# Phase M19 评审单（AI 调研 Skill 改版：关注列表慢速限量批量导入）

## 提审范围
Antigravity 在 `2686c41` 实现 M19（未单独提交评审单）。jing 要求 Claude 直接处理依赖冲突，因此由 Claude 建立本评审单、同步最新 main 与已通过的 M18 / M16 / M15，并完成审查。

- `docs/skills/comiket-x-research/SKILL.md`：改为“不问用户、一个指令跑完”，默认 C109、三天全查；
- `scripts/extract_following.js`：在用户自己已登录的浏览器里只读提取关注列表文字；
- `scripts/filter_candidates.mjs`：复用 M18 解析规则把关注账号分为“确定参展 / 待深挖 / 无关”，输出 CSV；
- `backend/server.py`：`GET /api/skills/comiket-x-research?format=zip` 下载完整包（SKILL.md + 两个脚本 + M18 解析器 + 当届格库），“📤 导入 CSV”弹窗新增“下载 Skill 完整包”按钮；
- `tests/test_m19_skill_following_batch.py` 与虚构的关注列表 HTML 样例。

### Round 1 · Claude 审查 + 代为同步（2026-12-19）

审核基线: 46e294c45cd5f4795143d1c9d7c17132223cb233

结论：**APPROVED_TERMINATE**。

**Claude 代为处理的部分（jing 要求）：**
1. 合入 M15 分支 `4449a7c`（已包含最新 main、M18、M16）。唯一冲突在 `SKILL.md` 的完整表头一节：保留 M19 的新结构，同时采用 M16 的 35 列表头（含 `heat_override`、`popularity_preset`），并保留 M14 起“粉丝数等未知时留空”的规则。已核对表头与服务端 `CSV_FIELDS` 完全一致。
2. **修复一个会让扫描几乎立刻停下的问题**：原脚本用整页文字检测“限流 / 验证”关键词，而整页文字包含被关注画师的简介，同人画师简介里很常见的“年齢制限”、“Try again”等会被误判为限流，扫描刚开始就停止。现在只检查页面本身（排除每个账号格子）的文字；真正的限流提示仍会立即停止。补了测试。

**审查结论（账号安全，jing 最关心的部分）：**
- 默认值写死在脚本里：滚动间隔 3–6 秒随机、打开主页间隔 8–15 秒随机、每 20 个主页歇 60–120 秒、单次最多 2,000 个关注 / 150 个主页，剩下的写进 `remaining.json` 隔天续跑。
- 严格只读：脚本不点击页面按钮、不调用 X 接口、不读 Cookie / Token，只读页面上显示的文字；唯一的 `click()` 是浏览器本地保存进度文件。
- 网站本身不访问 X，只接收 CSV；虚构样例与测试中无真实账号。
- 压缩包只打包固定的几个文件，不受请求参数影响。
- 测试：全量 162 个 OK（装 / 不装 PyMuPDF）；前端 JS 语法 OK；脚本无正则后行断言；`check-privacy` OK；文档门禁通过。

**合入顺序：本单包含 M18、M16、M15，请按 M18 → M16 → M15 → M19 的顺序合入。**

#### 合入说明（给 jing）
- **改了什么**：“📤 导入 CSV”里可以下载 AI 调研 Skill 完整包。交给本地 AI 后，它不会问你问题，直接用脚本慢慢读你的 X 关注列表，先用规则筛出今年参展的画师，只有认不出展位的少数人才去看主页，最后生成 CSV 让你导入。
- **为什么**：以前让 AI 一个个看主页，又慢又费 token，还容易因为太快被 X 限制。
- **防封号**：全程只读、慢速、限量，一看到限流或验证提示就停下保存进度；我修了一个会因为画师简介里写“年齢制限”就误停的问题。
- **影响范围**：Skill 文档与脚本、Skill 下载接口、导入弹窗一个按钮。**合入后需要重新部署**（看板自动触发）。
- **风险**：低。网站本身不碰 X。
- **测试**：162 个测试全过。
- **合入后要做的**：下载 Skill 完整包，让本地 AI 先跑一小段（比如 200 个关注）看看结果。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 09:06（看板按钮）
jing 于 2026-12-19 09:06 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
