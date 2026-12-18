---
phase: phase-redact-deploy-url
specs:
  - specs/m0-governance
branch: test/integration
reviewed_commit: b7b9c047f1bbda0c93b3927bdcb120a6efac76f6
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: claude-thread
release_revision: ""
release_url: ""
updated_at: 2026-12-19T00:49:01+08:00
---

# Phase Redact-Deploy-URL 评审单（隐去线上地址与 GCP 项目编号 + 门禁拦截）

## 背景
仓库是公开的。jing 要求线上网址不能泄露；此前评审单 `release_url`、`specs/README.md`、M6 `testing.md` 与 `tests/test_m6_batch2.py` 里写着 Cloud Run 完整地址、服务名和 GCP 项目编号。

## 提审范围（分支 `fix/redact-deploy-url` `b7b9c04`，基于 `main` `3334b68`）
1. 把线上地址替换为 `<线上地址已隐去>`，服务名前缀替换为 `<service>-`，测试中的项目编号换成假编号 `123456789012`（涉及 `docs/reviews/phase-m0-fix / m6-drive-header / m6-fix / m6` 评审单、`specs/README.md`、`specs/archive/m6-google-auth-cloud-sync/testing.md`、`tests/test_m6_batch2.py`）。
2. `scripts/agent_guard.py check-privacy` 新增文件内容扫描：已跟踪或暂存文件中出现 Cloud Run 默认域名即报错（pre-commit 钩子会拦截）。
3. 新增回归测试 `test_check_privacy_blocks_cloud_run_url_in_content`；`AGENTS.md` 第 5 节补充红线：`release_url` 留空、不写服务名与项目编号。
4. `specs/archive/m0-governance/testing.md` 追加测试记录。

> 合入 `test/integration` 时，同步隐去了仅存在于 `test/integration` 的 `docs/reviews/phase-2-review.md` 以及 `phase-m6-fix-review.md` 中的地址（均为 `docs/reviews/`，不影响 `reviewed_commit` 一致性）。
> 注意：旧提交历史里仍有这些地址，彻底清除需要改写历史，待 jing 决定。

## 测试同步摘要
- 分支 `fix/redact-deploy-url`：`python3 -m unittest discover -s tests` → **90 / 90 OK**；`check-privacy` → OK
- 合并后 `test/integration`：**105 / 105 OK**；`check-privacy` → OK；`git grep` 无残留

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-19）

审核基线: b7b9c047f1bbda0c93b3927bdcb120a6efac76f6

结论：**APPROVED_TERMINATE**。

- 基线正确：基于 main `3334b68`，单个提交，与最新 main `5a44151` 合并无冲突。全量测试 OK。
- **清理是否干净（独立核验）**：用真实服务名前缀、真实项目编号和 `run.app` 三个关键词对 `b7b9c04` 与当前 `test/integration` 全量 `git grep`：真实服务名和项目编号 **0 处残留**；`run.app` 只剩 AGENTS.md、`agent_guard.py`、m0 testing.md 里描述规则的通配写法（`*.run.app`），不是真实地址。测试里原来和项目编号相同的 OAuth Client ID 前缀也换成了假编号。
- 门禁：`check-privacy` 新增对已跟踪/暂存文件内容的扫描，两个正则覆盖新版（`服务名-项目编号.区域.run.app`）和旧版（`*.a.run.app`）Cloud Run 默认域名；新增回归测试先命中、换占位符后放行。测试里的示例地址是拼接出来的，不会被自己的门禁拦住。
- 合并演练：本单 + CI 修复 + M11 一起合到最新 main，无冲突，108 个测试 OK，`check-privacy` OK。

非阻塞建议：
1. 门禁只认完整网址，单独写服务名（如 `xxx-00013-abc` 这种版本号）或 10 位项目编号不会被拦。后续可以把真实服务名前缀做成本地私有配置（不进仓库）再加进扫描。
2. 旧提交历史里仍能看到这些信息。彻底清除要改写公开仓库历史（强推、所有人重新克隆），是否做由 jing 决定；更省事的办法是让线上服务换一个新的服务名/地址，旧地址自然作废。
3. 每次 `check-privacy` 会读取所有已跟踪文件（单文件 2MB 上限），目前仓库规模耗时可以忽略。

#### 合入说明（给 jing）
- **改了什么**：把仓库里所有写着线上网址、Cloud Run 服务名和 GCP 项目编号的地方换成了占位符（评审单、Spec 索引、M6 测试记录、一个测试文件）；门禁脚本新增一条规则，以后任何人（包括 Gemini）提交里只要出现 Cloud Run 网址，提交就会被拦下；AGENTS.md 也写进了这条红线。
- **为什么**：仓库是公开的，你不希望线上地址和项目编号被别人看到。
- **影响范围**：只改文档、测试和本地门禁脚本，不涉及网站代码。**不需要重新部署**。
- **风险**：低。注意：合入后，基于旧 main 的分支如果还带着旧地址，推送时会被门禁拦下，需要先同步 main（现在待合入的 M11 和 CI 修复我已经验过，不受影响）。
- **测试**：全量测试通过；我独立搜过全仓，真实服务名和项目编号已无残留。
- **合入后要做的**：旧的提交历史里仍然有这些信息。想彻底不暴露，最省事的是以后换一个新的线上服务地址；改写历史也行，但比较折腾，需要你决定。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

### 主管终审 · 2026-12-19 00:49（看板按钮）
jing 于 2026-12-19 00:49 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
