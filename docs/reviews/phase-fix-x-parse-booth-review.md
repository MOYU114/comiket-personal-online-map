---
phase: phase-fix-x-parse-booth
specs:
  - specs/fix-x-parse-booth
branch: test/integration
reviewed_commit: 0f49b2c3636191d8de120f8d9e4abff5dddce30e
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-19T01:19:09+08:00
---

## X 展位解析与错误分类

`fix/x-parse-booth` 基于 `6dbe5f5`。保留社团原字形，按来源和完整度选展位，裸区块仅查官方格。404/不可见返回 422，连接失败返回 504；界面展示原提示。Spec 和测试使用虚构身份。

`python3 -m unittest discover -s tests -v` 分支和集成均 111/111；TX-1–6 和 Node 黄金比对见 `specs/fix-x-parse-booth/testing.md`。隐私门禁通过。

### Round 1 · Claude 审查（2026-12-19）

审核基线: 0f49b2c3636191d8de120f8d9e4abff5dddce30e

结论：**APPROVED_TERMINATE**。

- 说明：本单按旧的 `fix-x-parse-booth` 规格实现；jing 随后把它并入 M18（手动导入为主）。本单内容正好是 M18 的 §3.1 解析规则和 §3.4 抓取报错分类，可以先合入，M18 后续在此基础上做粘贴识别卡片。
- 解析：`東1【ア31ab】`、`東１ホール ア31ab`、`東地区 東1ホール ア-31ab`、`東1 ア-31 ab`、只写区块 `ア31ab` 等写法都能识别；只写区块时必须能在官方格库查到才接受，避免把普通文字误认成展位。Python 与新的 `static/core/x_parser.js` 跑同一组 fixtures，结果逐条一致。
- 报错：fxtwitter 404 / “User not found” → 422 + “看不到这个账号…请粘贴”；超时/网络 → 504 + “暂时连不上”。前端直接显示后端文案。
- 隐私：fixtures 只用虚构名字（サンプル / テスト），全仓无真实画师账号。
- 测试：本分支 111 个测试 OK；与另外三单在最新 main 上合并演练无冲突，`check-privacy` OK。

非阻塞建议：
1. `static/core/x_parser.js` 的正则用了后行断言 `(?<!...)`，iOS 16.4 以前的 Safari 不支持，会让这个文件加载失败（只影响它自己，目前页面还没调用它）。M18 接入粘贴识别卡片时建议改写成不用后行断言的写法。
2. 用户写 `西1 あ-12a` 时会按官方格库纠正为 `西2 あ-12a`（区块あ在西2）。这是正确的，但识别结果卡片里最好提示“已按官方配置图纠正馆号”。
3. Spec 目录仍叫 `specs/fix-x-parse-booth`；M18 开工时把执行记录并入 `specs/m18-manual-paste-import` 后可删除旧目录。

#### 合入说明（给 jing）
- **改了什么**：
  - 展位识别能认更多写法了：带括号的 `東1【ア31ab】`、全角的 `東１ホール`、`東地区 東1ホール ア-31ab`、只写 `ア31ab` 等，都能认成标准的 `東1 ア-31ab`；社团名也能从 `サークル「X」は、…に配置` 这类通知里取出来。
  - 链接抓取失败时不再只说“上游服务请求失败”，而是告诉你原因：看不到这个账号（锁推/敏感）就提示你粘贴原文；连不上就提示稍后再试。
- **为什么**：线上实测有画师的昵称和配置通知完全认不出展位；抓取失败时用户不知道该怎么办。这是 M18“粘贴识别”的地基。
- **影响范围**：后端解析与抓取、前端报错显示、新增一个前端解析模块。**合入后需要重新部署**。
- **风险**：低。解析变宽松了，但只写区块的写法必须能在官方格库查到才会采用。
- **测试**：全量 111 个测试通过，新增的识别样例在后端和前端结果完全一致。
- **合入后要做的**：部署后在“添加摊位”里粘贴一段画师的告知文字试试。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 01:19（看板按钮）
jing 于 2026-12-19 01:19 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
