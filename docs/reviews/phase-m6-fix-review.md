---
phase: phase-m6-fix
specs:
  - specs/m6-google-auth-cloud-sync
branch: test/integration
reviewed_commit: 45ac4015ba08ba9bdc8aac9f48eebc0a26c19064
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T22:43:00+08:00
---

# Phase M6-Fix 评审单（修复 `api()` 自定义 headers 覆盖 `Content-Type` 导致云盘接口 HTTP 415）

## 背景与根因
- 在 Cloud Run 线上环境（`cmk-4cac2839-00010-gpj`，`https://cmk-4cac2839-8473605476.asia-northeast1.run.app`）完成真实浏览器实测时：邮箱登录、Google 登录、连接本人云盘（`drive.file` 授权）均正常通过，但点击「一键新建我的 Comiket 表格」调用 `POST /api/cloud/create-sheet` 返回 **HTTP 415**（`Content-Type 必须为 application/json`）。
- 根因：[static/app.js](../../static/app.js) 中 `api(url, opts = {})` 将 `...fetchOpts` 放在了 `headers` 之后，导致凡传入 `opts.headers`（如 `headers: driveAuthHeaders()` 携带 `X-Google-Access-Token`）的 M6 云盘写接口，默认 `"Content-Type": "application/json"` 被 `...fetchOpts` 整体覆盖抹除，浏览器改发 `text/plain;charset=UTF-8` 从而触发后端严格 JSON 校验 415。

## 提审范围（独立热修分支 `fix/m6-api-headers` `45ac401`，已 rebase 至最新 `main` `94d5b66`）
1. **`static/app.js`**：
   - 在 `api(url, opts = {})` 中将 `headers` 从 `opts` 解构出来，并把 `headers: { "Content-Type": "application/json", ...(headers || {}) }` 置于 `...fetchOpts` 之后；确保传入 `X-Google-Access-Token` 等自定义请求头时保留 `"Content-Type": "application/json"`，同时仍支持显式覆盖 `Content-Type`。
2. **`tests/test_m6_batch2.py`**：
   - 新增真实 Node 执行回归测试 `test_frontend_api_preserves_content_type_with_custom_headers`：提取 `static/app.js` 的 `api()` 函数并以 mock `fetch` 实跑验证：
     - 携带 `X-Google-Access-Token` 的 `POST /api/cloud/create-sheet` 同时保留 `Content-Type: application/json` 与 `X-Google-Access-Token`；
     - 不传 `headers` 的默认请求仍保留 `Content-Type: application/json`；
     - 显式传入自定义 `Content-Type` 时仍可按预期覆盖。
3. **`specs/archive/m6-google-auth-cloud-sync/testing.md`**（分支上对应 `specs/m6-google-auth-cloud-sync/testing.md`，合并自动对齐归档路径）：
   - 新增用例 `T6-8` 与本次线上实测发现及修复复测记录。

> **备注**：
> - 本修复分支 `fix/m6-api-headers`（`45ac401`）基于最新 `main`（`94d5b66`）独立切出并 rebase，仅含上述 3 个文件最小改动；按新规则 `reviewed_commit` 直接填修复分支最新提交 `45ac401`，审核通过后可独立合入 `main`、不与 `phase-2` 耦合。
> - 顺查发现 `test/integration` 上 M3 新增的 `static/core/data_provider.js`（第 335–339 行 `createWebApiProvider`）存在同款 `...opts` 覆盖 `headers` 写法；因该文件不在 `main` 且属于 `phase-2`，未混入本单，留待 `phase-2` Round 2 一并修复。

## 测试同步摘要（详见 `specs/archive/m6-google-auth-cloud-sync/testing.md`）
- 独立热修分支 `fix/m6-api-headers`（`45ac401`，基于 `main` `94d5b66`）：`python3 -m unittest discover -s tests -v` → **57 / 57 PASS**（`10.500s`）
- 集成测试分支 `test/integration`（`515a4cb`）：`python3 -m unittest discover -s tests -v` → **79 / 79 PASS**
- `node --check static/app.js && node --check static/mobile.js && node --check static/core/map_viewport.js`：**PASS**
- `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m6-google-auth-cloud-sync`：**PASS**

---

## Claude 评审意见区

<!-- Claude 审核指引：若需修改请将 frontmatter status 改为 CHANGES_REQUESTED 并列明 R1/R2...；若全部通过请改为 APPROVED_TERMINATE 并在正文独占一行写入终止指令标记 -->

---

## Antigravity 修复回复区
