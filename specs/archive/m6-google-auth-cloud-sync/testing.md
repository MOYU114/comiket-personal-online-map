# M6 · 测试文档（v2 修订版 · 与 Claude 评审同步）

## 1. 测试用例清单

| 编号 | 场景 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T6-1 | 账号切换 `POST /api/auth/google-token`（R1） | 校验 `tokeninfo.aud != client_id` 被拒、`email_verified != true` 被拒；有效 token 走 `userinfo` 正常切换；登出调用 `disableAutoSelect()` 并清内存 Drive Token；账号 A→B 会话与数据完全隔离 | ✅ 通过（Batch 1） |
| T6-2 | Drive 授权账号核对 `sub`/`aud`/`scope`（R2） | 账号 A 登录但用账号 B 授权的 Drive Token 调用 `/api/cloud/*` 必须返回 **403 账号不一致**；缺少 `drive.file` scope 或 `aud` 不匹配返回 403；非 Google 用户返回 403 | ✅ 通过（Batch 2） |
| T6-3 | Picker 配置与无 Key 降级（R2） | `/api/config` 正确返回 `google_picker_api_key` 与 `google_app_id`；未配置 Key 时一键建表仍完整可用，Picker 按钮优雅降级不报错 | ✅ 通过（Batch 2） |
| T6-4 | 一键建表与用户凭证推拉（R2） | `POST /api/cloud/create-sheet` 写入 `sheet_auth_mode='user_oauth'` 与表头；推送强制 `valueInputOption=RAW`；Token 仅内存流转不入库/不写日志 | ✅ 通过（Batch 2） |
| T6-5 | 拉取预览与合并精确规则（R3） | `pull/preview` 零写副作用；`merge` 按 `id` → `(handle, day)` → `(artist, booth, day)` 正确匹配（含无 handle 摊位），保留本地独有摊位且 `local.bought=True` 不被远端 `false` 冲掉；`replace` 整表替换；取消零改动 | ✅ 通过（Batch 2） |
| T6-6 | 老绑定迁移与旧 SA 下线（Batch 3 + R4） | `sheet_auth_mode='legacy_sa'` 老绑定保留原 Sheet 链接并提示一次性重新授权；无 `X-Google-Access-Token` 绝不回退 SA；`cloud_sync.SCOPES` 仅剩 `devstorage.read_write`；`.env.example`/`auth.py` 零死配置死导入 | ✅ 通过（Batch 3） |
| T6-7 | CSP、安全与 GCS 全量回归 | 严格 CSP 无 `'unsafe-inline'`、无内联 `onclick=`、GCS 快照推拉与全量单测绿灯 | ✅ 通过（Batch 3） |
| T6-8 | `api()` 自定义 headers 保留 JSON `Content-Type` | `static/app.js` `api()` 传入 `headers: { "X-Drive-Access-Token": ... }` 时保留默认 `"Content-Type": "application/json"`（且仍允许显式覆盖 `Content-Type`），杜绝 `/api/cloud/create-sheet` 等接口触发 HTTP 415 | ✅ 通过（`fix/m6-api-headers`） |
| T6-9 | Cloud Run/GFE `X-Drive-Access-Token` 请求头迁移与 401 状态徽章同步 | 前端 `driveAuthHeaders()` 改发 `X-Drive-Access-Token`（规避 GFE/Cloud Run 剥离外部 `X-Google-*` 请求头），不再发送 `X-Google-Access-Token`；后端 `_read_drive_access_token()` 优先读取 `X-Drive-Access-Token` 并兼容回退 `X-Google-Access-Token`；`api()` 捕获 401 `DRIVE_AUTH_REQUIRED` 清除内存 Token 时同步刷新云盘弹窗授权徽章 | ✅ 通过（`fix/m6-drive-token-header`） |

## 2. 实测记录
- **Batch 1（分支 `feat/m6-google-auth-cloud-sync`）· `2026-12-18 20:42 +08:00`**：
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m6-google-auth-cloud-sync` → **OK**
  - `python3 -m unittest discover -s tests -v` → **37 / 37 PASS**（新增 `tests/test_m6_batch1.py` 4 项测试：双校验 `tokeninfo.aud` + `userinfo`、防抢注一致性、A→登出→B HTTP 端到端切换隔离与 413 体积限制、前端 `disableAutoSelect()` + 死配置清理回归）
  - `node --check static/app.js` → **OK**
- **Batch 2（分支 `feat/m6-google-auth-cloud-sync`）· `2026-12-18 20:49 +08:00`**：
  - `python3 -m unittest discover -s tests -v` → **40 / 40 PASS**（新增 `tests/test_m6_batch2.py` 3 组端到端与安全测试：`sub`/`aud`/`scope` 403 拦截、无 handle 摊位匹配 + `bought` 保留合并、`create-sheet` + `user_oauth` 禁回退 SA 401 + `pull/preview` 零副作用 + Picker 配置与 CSP 校验）
  - `node --check static/app.js` → **OK**
- **Batch 3（分支 `feat/m6-google-auth-cloud-sync`）· `2026-12-18 21:03 +08:00`**：
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m6-google-auth-cloud-sync` → **OK**
  - `python3 -m unittest discover -s tests -v` → **43 / 43 PASS**（`6.207s`，新增 `tests/test_m6_batch3.py` 3 组测试：服务端 `SCOPES` 收紧仅剩 `devstorage.read_write`、彻底移除 `_ensure_sheet_verified`/`schedule_user_sheet_push`、`_schedule_user_sync` 仅触达 GCS、`legacy_sa` 老绑定 401 零回退 + 保留原链接 + 平滑迁移 `user_oauth`、前端迁移指引与移除旧验证码 UI + 零内联 `onclick=` 回归，同步更新 `tests/test_planner.py` 为本人 OAuth 隔离测试）
  - `node --check static/app.js` → **OK**
- **集成回归（`feat/m6-google-auth-cloud-sync` 合入 `test/integration`，叠加 Phase 1 M1+M2）· `2026-12-18 21:08 +08:00`**：
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m1-mobile-ui specs/m2-vector-map specs/m6-google-auth-cloud-sync` → **OK**
  - `python3 -m unittest discover -s tests -v` → **54 / 54 PASS**（`9.540s`，M0 门禁 + M1 移动端 + M2 矢量地图 + M6 Batch 1–3 全量绿灯）
  - `node --check static/app.js && node --check static/mobile.js && node --check static/core/map_viewport.js` → **OK**
- **Round 2 评审修复复测（`fix/m6-review` → `test/integration`）· `2026-12-18 21:20 +08:00`**：
  - 修复 Claude 第 1 轮评审 **R1**（`static/app.js` 全部 9 类摊位写操作：新增/保存、删除、patch、自定义调序、重置排序、热度刷新有更新时、壁摊批量设 S、清空当日、CSV 导入均触发 2.5s 防抖 `scheduleFrontendAutoSync()`，避免删除/清空后被 `merge` 回弹）、**R2**（去掉 `expires_in` 的 300s 人工下限）、**R3**（`backend/db.py` 新增 `_parse_day` 兼容 `1日目`/`Day 2` 并跳过单行不可解析异常行，`pull_user_sheet` 返回 `skipped_rows` 并在前端提示）、**R4**（对齐 Google Picker 官方 CSP 域清单：`script-src`/`style-src` 放行 `https://www.gstatic.com`，`frame-src` 放行 `https://drive.google.com`，`connect-src` 放行 `https://apis.google.com` 与 `https://www.googleapis.com`，保持 `script-src` 零 `'unsafe-inline'`；注：真实浏览器配置 `GOOGLE_PICKER_API_KEY` 的实点验收待 Cloud Run 配置 Key 后补充，当前未配 Key 时优雅降级为一键建表）。
  - 全量复测：`python3 -m unittest discover -s tests -v` → **55 / 55 PASS**；`node --check static/app.js static/mobile.js static/core/map_viewport.js` → **OK**。
- **线上实测热修复（`fix/m6-api-headers`）· `2026-12-18 22:34 +08:00`**：
  - Cloud Run（`cmk-4cac2839-00010-gpj`）真实浏览器实测发现：`static/app.js` `api()` 中 `...fetchOpts` 位于 `headers` 之后，导致传了 `X-Google-Access-Token` 的 `POST /api/cloud/create-sheet` 等请求丢失 `Content-Type: application/json`，触发后端严格校验返回 HTTP 415。
  - 修复：在 `api()` 中解构 `headers` 并将 `headers: { "Content-Type": "application/json", ...(headers || {}) }` 置于 `...fetchOpts` 之后；在 `tests/test_m6_batch2.py` 新增 Node 实跑回归测试 `test_frontend_api_preserves_content_type_with_custom_headers`。
  - 验证：`python3 -m unittest discover -s tests -v` → **56 / 56 PASS**（`9.781s`）；`node --check static/app.js static/mobile.js static/core/map_viewport.js` → **OK**；`agent_guard.py check-branch && check-privacy && check-spec specs/m6-google-auth-cloud-sync` → **OK**。
- **线上实测热修复（`fix/m6-drive-token-header`）· `2026-12-18 23:25 +08:00`**：
  - Cloud Run（`cmk-4cac2839-00013-k4w`）真实浏览器实测发现：Google Front End (GFE) / Cloud Run 会剥离外部 `X-Google-*` HTTP 请求头，导致前端发送的 `X-Google-Access-Token` 无法到达容器，`POST /api/cloud/create-sheet` 在已授权后仍返回 HTTP 401 `DRIVE_AUTH_REQUIRED`；同时 `api()` 捕获 401 清空 `ui.googleDriveToken` 后未同步刷新弹窗授权徽章。
  - 修复：
    - `static/app.js`：`driveAuthHeaders()` 改为发送 `X-Drive-Access-Token`；抽出 `refreshCloudAuthBadges()`，在 `api()` 捕获 401 `DRIVE_AUTH_REQUIRED` 清空内存 Token 后同步刷新 `#cloudDriveTokenBadge` 与 `#cloudAuthModeBadge`（且不覆盖表单未保存输入）。
    - `backend/server.py`：统一使用 `_read_drive_access_token()`（覆盖 `/api/cloud/settings`、`/api/cloud/create-sheet`、`/api/cloud/push`、`/api/cloud/pull/preview`、`/api/cloud/pull`），优先读取 `X-Drive-Access-Token` 并兼容回退 `X-Google-Access-Token`；同步更新 `backend/cloud_sync.py` 头部注释。
    - `tests/test_m6_batch2.py`：新增 `test_http_drive_access_token_header_end_to_end_and_fallback`（端到端验证 5 个云盘接口、`X-Drive-Access-Token` 优先级与旧头回退）与 `test_frontend_uses_drive_access_token_header_and_refreshes_badges_on_401`（静态断言零 `X-Google-Access-Token` + Node 实跑验证 `driveAuthHeaders()` 与 401 徽章刷新）。
  - 验证：`python3 -m unittest discover -s tests -v` → **81 / 81 PASS**（`12.551s`）；`node --check static/app.js` → **OK**；`python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m6-google-auth-cloud-sync` → **OK**。
