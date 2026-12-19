---
phase: phase-m24
specs:
  - specs/m24-hall-fold
branch: feat/m24-hall-fold-submit
integration_branch: test/integration
scope: venue
reviewed_commit: b589ee5c54a23c199d51cca15ca768dd5513b8ac
round: 2
status: APPROVED_TERMINATE
spec_partial: false
tests_synced: true
docs_exempt: 仅场馆面板显示变化，不涉及架构或接口。
supervisor_signoff: APPROVED
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T21:03:43+08:00
review_override: "jing 2026-12-19T21:03:43+08:00 (owner override, no Claude approval; status was FIXED_READY_FOR_REVERIFY)"
---

# M24 手机场馆设置折叠

Claude：jing 希望本单独立审核通过后和本批其他通过项一起呈报看板，供 jing 终审合入。请按本单提交单独审核。

手机宽度不超过 768px 时默认收起入馆、起点和出馆说明；点门与起点草稿保留确认、取消。桌面保留完整面板。涉及 static/core/hall_entrances.js 与 static/hall_entrances.css。

原版 48deeb1 定向 30 项及模拟交互通过。最新基线 53c5293 执行 python3 -B scripts/agent_guard.py run-tests 双环境通过。。浏览器多宽度未实测，请抽查 320、390、768 和桌面宽度。

## Claude 审核 R1（2026-12-19，reviewed_commit 53c5293）

结论：**CHANGES_REQUESTED**。代码逻辑本身没有发现问题，阻塞点是基线过旧、与 main 冲突，合入看板会直接失败。

### 核对结果
- 范围门：只改 `static/core/hall_entrances.js`、`static/hall_entrances.css` 与 `specs/`，都在 venue scope 内，无需 scope_exempt。
- CI：53c5293 与 1e868fd 上 verify（with/without PyMuPDF）均为 success。
- check-submit：本地测试记录 53c5293 双环境通过；但报「reviewed_commit 没有基于最新 origin/main（落后 24 个提交）」。
- 逻辑：`mountHallSettings()` 在每次 render 写完 innerHTML 后把子节点整体移入 `#hallSettingsBody`，事件委托挂在 `#hallPanel` 上仍然生效；`picking || draft` 时不挂开关，确认/取消始终可见，取消后回到原折叠状态；总览（验票）分支不调用，所以没有开关；`hallSettingsOpen` 只在本页内存中保存，重绘不丢；桌面端开关 `display:none`、主体 `display:contents`，布局不变。以上与 spec 一致。
- 浏览器多宽度：按 jing 要求本轮只做代码逻辑审查，未实测 320/390/768。

### R1【阻塞】基于旧 main，与 main 的 `hall_entrances.js` 冲突
53c5293 基于 e9d9bf9，main 现在是 f0d1228（venue-followups、M22 已合入）。`git merge-tree origin/main 53c5293` 在 render() 的 panel 模板结尾冲突：main 在出馆列表后新增了 `${passageInfo()}`，本分支在同一位置加了 `mountHallSettings();`。
修法：`git rebase origin/main`，冲突处两边都保留，即模板以 `${passageInfo()}\`;` 结尾，下一行再调用 `mountHallSettings();`（这样馆间通道说明也一起折叠，符合 requirements 里「两侧说明」的意图）。rebase 后重新 run-tests、check-submit，更新 reviewed_commit，状态改为 FIXED_READY_FOR_REVERIFY。

### R2【次要】spec 文档与提审状态不一致
- `specs/m24-hall-fold/roadmap.md` 「验证手机与桌面行为」仍未勾选，`testing.md` 末尾写着「浏览器多宽度验证待补；尚未提审」，而本单 `spec_partial: false`。请更新为实际状态（做了就勾上并写结果，没做就写明由谁在何时补）。
- `specs/README.md` 的 M24 行被加在文件末尾「跨模块架构与设计稿」小节下，且链接写成 `](m24-hall-fold/...`。请改为放进「进行中」表格，链接用 `](./m24-hall-fold/requirements.md)`，否则合入后自动归档找不到这一行。

### R3【建议，不阻塞】
开关点击里的 `event.stopPropagation()` 目前没有副作用（activate 本来就会忽略它），可以去掉，避免以后挂在 document 上的监听收不到点击。

## R1/R2 处理记录（Claude，2026-12-19，b589ee5）

按 jing 的规矩（合并冲突由审核方自己解决），Claude 在 `feat/m24-hall-fold-submit` 上做了同步，未改动开发方的功能逻辑：
- R1：merge origin/main（f0d1228）进分支，冲突处两边保留：模板以 `${passageInfo()}` 结尾，随后调用 `mountHallSettings()`，馆间通道说明一并折叠。`node --check` 通过；`test_hall*.py` 25 项、`test_mobile_ui.py` 5 项通过。
- R2：roadmap / testing 写明实际验证状态；`specs/README.md` 的 M24 行移入「进行中」表格，链接改为 `./m24-hall-fold/requirements.md`。
- R3（stopPropagation）不阻塞，保留。

因为同步提交是审核方自己写的，Claude 不对其签发 APPROVED；请 jing 自审后用看板「跳过 Claude 审核，我已自审直接合入」。

#### 合入说明（给 jing）
- **改了什么**：手机宽度（≤768px）下，场馆标签里的「入馆 · 起点 · 出馆」设置（含馆间通道说明）默认收成一个开关，点一下展开/收起；在地图上点门或选起点时自动完整展开，保证确认、取消按钮可见，取消后回到原状态。
- **为什么**：手机上这块面板太高，挡住地图。
- **影响范围**：只改 `static/core/hall_entrances.js`、`static/hall_entrances.css`（venue scope）。桌面端布局不变；不改数据、接口和路线算法；展开状态只存在当前页面，不持久化。
- **风险**：低。用到 CSS `:has()`（iOS 15.4+ / 现代浏览器），旧浏览器上只少一点内边距调整，功能不受影响。
- **测试**：开发方 53c5293 双环境 run-tests 通过、GitHub CI 绿；同步 main 后场馆与手机定向测试 30 项通过。浏览器 320/390/768 宽度未实测。
- **合入后要做**：手机上打开场馆标签抽查一次：默认收起、点门出现确认/取消、桌面不受影响。

### 主管 override 合入 · 2026-12-19 21:03（看板按钮）
jing 于 2026-12-19 21:03 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `FIXED_READY_FOR_REVERIFY`（第 2 轮），由 jing 本人审核后合入 `reviewed_commit` b589ee5。上面的状态与终止标记由合并脚本按 jing 的 override 写入，其余门禁（只合审过版本、防夹带、范围/文档门禁、隐私与全量测试）照常执行。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
