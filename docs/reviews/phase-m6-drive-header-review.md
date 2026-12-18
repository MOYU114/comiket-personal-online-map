---
phase: phase-m6-drive-header
specs:
  - specs/m6-google-auth-cloud-sync
branch: test/integration
reviewed_commit: 1006bb0517a3e315d4e39ed246caa64900a29ddf
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:42:22+08:00
---

# Phase M6-Drive-Header 评审单（热修：Cloud Run 上 `X-Google-Access-Token` 被 GFE 剥离导致 `DRIVE_AUTH_REQUIRED`）

## 背景与根因
- Cloud Run 线上实测（`cmk-4cac2839-00013-k4w`）：415 已修复，但 `POST /api/cloud/create-sheet` 在 Drive 授权成功后立即返回 HTTP 401 `DRIVE_AUTH_REQUIRED`（`backend/cloud_sync.py` 中 `access_token` 为空）。
- 根因：Google Front End / Cloud Run 会在请求到达容器前剥离外部 `X-Google-*` 请求头，前端用 `X-Google-Access-Token` 传递的 Drive access token 在后端永远读不到。
- 次要问题：`api()` 捕获 401 `DRIVE_AUTH_REQUIRED` 并清空 `ui.googleDriveToken` 后，云盘弹窗的授权徽章未刷新，仍显示「✅ 本会话已授权」。

## 提审范围（独立热修分支 `fix/m6-drive-token-header` `1006bb0`，基于最新 `origin/main` `cb016e1`，单提交）
1. **`backend/server.py`**：新增集中式 `_read_drive_access_token()`，5 个 Drive 接口（`/api/cloud/settings`、`/create-sheet`、`/push`、`/pull/preview`、`/pull`）优先读取 `X-Drive-Access-Token`，回退兼容旧头 `X-Google-Access-Token`。
2. **`backend/cloud_sync.py`**：模块注释头名同步。
3. **`static/app.js`**：`driveAuthHeaders()` 改发 `X-Drive-Access-Token`（文件内不再出现 `X-Google-Access-Token`）；抽取 `refreshCloudAuthBadges()`，`api()` 捕获 401 `DRIVE_AUTH_REQUIRED` 时刷新徽章，且不覆盖未保存的表单输入。
4. **`tests/test_m6_batch2.py`**：新增端到端 HTTP 回归（新头、旧头回退、优先级）与前端 Node 实跑回归（无旧头、401 后徽章重置）。
5. **`specs/archive/m6-google-auth-cloud-sync/testing.md`**：新增 T6-9 与测试运行记录。

> 备注：已由独立 Verifier 在干净 worktree 对 rebase 前的 `5c6d44f` 验证；仅因 `main` 前进（仅文档变更）而 rebase 为 `1006bb0`，代码无变化。归档 Spec 的 design/roadmap 中仍有历史文字提及旧头名（非阻塞，未改）。

## 测试同步摘要（详见 `specs/archive/m6-google-auth-cloud-sync/testing.md`）
- 热修分支 `fix/m6-drive-token-header`（`1006bb0`）：`python3 -m unittest discover -s tests` → **81 / 81 OK**
- `node --check static/app.js`：OK
- `python3 scripts/agent_guard.py check-privacy` / `check-spec specs/m6-google-auth-cloud-sync`：OK
- 集成分支 `test/integration`（合入 M13 plan + 本修复后）：`python3 -m unittest discover -s tests` → **81 / 81 OK**。

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

### Round 1 · Claude 审查（2026-12-18）

审核基线: 1006bb0517a3e315d4e39ed246caa64900a29ddf

结论：**APPROVED_TERMINATE**。

- 基线：父提交 `cb016e1`（比最新 main `01f85c4` 早一个文档合入，二者无文件重叠，看板脚本可直接三方合并）。全量 81 个测试 OK。
- 根因成立：Google Front End 会把外部请求里 `X-Google-` 开头的头当作保留头剥掉，所以线上 Cloud Run 收不到 `X-Google-Access-Token`，云盘授权一直失败。改为 `X-Drive-Access-Token`，后端两个头都认（旧头兜底），前端只发新头；全仓已无前端发送旧头的地方。
- 顺带把授权徽章刷新抽成 `refreshCloudAuthBadges()`，token 失效（401 `DRIVE_AUTH_REQUIRED`）时立即把徽章改回“未授权”，逻辑与原 `renderCloudModal` 一致。
- 同源请求，不涉及 CORS 预检；token 校验（`verify_user_drive_token` 的 sub/aud/scope）没有变化。

#### 合入说明（给 jing）
- **改了什么**：网页把 Google 云盘授权交给服务器时用的请求头，从 `X-Google-Access-Token` 改名为 `X-Drive-Access-Token`。服务器两个名字都认。
- **为什么**：Google 的云服务入口会把所有 `X-Google-` 开头的请求头当成它自己的保留字段删掉，所以线上一直收不到你的授权，云同步、建表都会失败。本地测试发现不了，只有线上才出现。
- **影响范围**：后端 `backend/server.py`、前端 `static/app.js`。**合入后需要重新部署**。
- **风险**：低。授权校验的规则没变，只是换了个传递的名字；旧名字仍然兼容。
- **测试**：全量 81 个测试通过，新增测试覆盖新旧两个头都能被读到。
- **合入后要做的**：部署后在线上点一次“授权我的 Google 云盘”→“新建表格”→“推送”，确认能成功。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）

### 主管终审 · 2026-12-18 23:42（看板按钮）
jing 于 2026-12-18 23:42 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
