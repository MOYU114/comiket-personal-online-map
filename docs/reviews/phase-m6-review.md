---
phase: phase-m6
specs:
  - specs/m6-google-auth-cloud-sync
branch: test/integration
reviewed_commit: 7deab767cbe01b6c6983588f71b800ca4f7a9ba3
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T21:09:00+08:00
---

# Phase M6 评审单（Google 账号稳定切换 + 本人增量授权云盘 + 拉取预览合并 + 协作协议更新）

## 提审范围
1. **Batch 1 — Google 账号稳定切换与死配置清理（R1 / R4-1）**：
   - `backend/auth.py`：抽离 `_login_or_register_google_identity(info)` 并新增 `verify_google_access_token(access_token)`（双校验 `tokeninfo.aud == GOOGLE_OAUTH_CLIENT_ID` + `openidconnect.googleapis.com/v1/userinfo` 的 `email_verified`）；
   - `backend/server.py`：新增 `POST /api/auth/google-token`（含认证限流与 64KB 体积上限）；
   - `static/index.html` / `static/app.js`：登出调用 `google.accounts.id.disableAutoSelect()` 并清理内存 Drive Token；登录页新增「🔄 使用其他 Google 账号」按钮走 `initTokenClient({ prompt: "select_account" })` → `/api/auth/google-token`；
   - `.env.example`、`README.md`、`deploy/cloudrun.sh`、`backend/auth.py`：清理失效的 `OWNER_EMAIL`、`GOOGLE_SHEET_ID`、`GOOGLE_SHEET_TAB` 死配置与未使用导入。
2. **Batch 2 — 本人增量授权云盘 + Picker/一键建表 + 拉取预览与合并（R2 / R3）**：
   - `backend/config.py` / `backend/auth.py` / `backend/db.py`：暴露 `google_picker_api_key` 与 `google_app_id`、用户返回 `google_linked`、`user_settings.sheet_auth_mode` 迁移、新增精确 `merge_user_booths`（匹配优先级：`id` → `(handle, day)` → `(artist, booth, day)`，保留本地独有摊位且保护本地 `bought=True`）；
   - `backend/cloud_sync.py` / `backend/server.py`：`verify_user_drive_token`（60s SHA-256 LRU 缓存，强制核对 `aud` + `drive.file` + `sub == user.google_sub`，错配返回 403 `DRIVE_PERMISSION_DENIED`，缺令牌返回 401 `DRIVE_AUTH_REQUIRED`）、`POST /api/cloud/create-sheet`、`POST /api/cloud/pull/preview`（只读零副作用）、`POST /api/cloud/pull`（`mode: "merge" | "replace"`）、严格 CSP 最小增量（无 `'unsafe-inline'`）；
   - `static/app.js` / `static/index.html`：`initTokenClient` 传 `hint: ui.user.email` 申请 `openid https://www.googleapis.com/auth/drive.file`（仅存 JS 内存）、一键新建表格 + Google Picker 选表（无 Key 优雅降级）、拉取预览三选一、前端 2.5s `AUTO_SYNC` 防抖。
3. **Batch 3 — 彻底下线旧共享服务账号 Sheets 同步 + 迁移指引 + 最小权限（R4-2）**：
   - `backend/cloud_sync.py`：服务端 `SCOPES` 收紧至仅 `["https://www.googleapis.com/auth/devstorage.read_write"]`（GCS 持久化零改动）；彻底删除 `_ensure_sheet_verified` 与 `schedule_user_sheet_push`；无 `X-Google-Access-Token` 严禁回退服务账号；`legacy_sa` 老绑定标记 `needs_migration=True` 并返回 401 引导迁移；
   - `backend/server.py`：`_schedule_user_sync` 仅调用 `schedule_gcs_backup()`；`/api/cloud/settings` 拒绝重新写入 `legacy_sa`；
   - `static/index.html` / `static/app.js`：移除旧版验证码 UI，新增 `#cloudLegacyMigrationBox` 迁移引导（保留原表格链接），非 Google 用户收口至本地 CSV 导入导出。
4. **流程协作协议同步更新**：
   - 按 jing 确认的新流程更新 `AGENTS.md`（流程图、4.2 节、4.4 节）与 `docs/reviews/README.md`：明确今后由 Claude（reviewer）负责合入 `main`，Antigravity 不执行向 `main` 合并且不修改 `supervisor_signoff`。

## 测试同步摘要（详见 `specs/m6-google-auth-cloud-sync/testing.md`）
- `python3 -m unittest discover -s tests -v`：**54 / 54 PASS**（`9.540s`，含新增 `tests/test_m6_batch1.py`、`tests/test_m6_batch2.py`、`tests/test_m6_batch3.py` 与更新后的 `tests/test_planner.py`）
- `node --check static/app.js && node --check static/mobile.js && node --check static/core/map_viewport.js`：**PASS**
- `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m1-mobile-ui specs/m2-vector-map specs/m6-google-auth-cloud-sync`：**PASS**

---

## Claude 评审意见区

（待 Claude 第 1 轮审核反馈）

---

## Antigravity 修复回复区

（待第 1 轮审核反馈）
