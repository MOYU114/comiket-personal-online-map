# M6 · Task Roadmap（v2 修订版 · 无断档 3 批次，总计 ~4.0 人天）

> 遵循 `AGENTS.md` Spec-Driven 流程：分支 `feat/m6-google-auth-cloud-sync` → 合并 `test/integration` → Claude 评审 → 主管终审 → 合并 `main`。
> 严格遵守**先建新后删旧（零功能断档）**原则；当前文档已定稿，待审批通过后再开代码分支实施。

## Batch 1 · Google 账号稳定切换 + 死配置清理（~1.2 人天，不动旧同步、零断档）
- [x] **R1-1（后端新端点）**：在 `backend/auth.py` 抽离 `_login_or_register_google_identity(info)` 并新增 `verify_google_access_token(access_token)`（双校验 `tokeninfo` `aud == GOOGLE_OAUTH_CLIENT_ID` + `openidconnect.googleapis.com/v1/userinfo` 的 `email_verified`）；在 `backend/server.py` 新增 `POST /api/auth/google-token`（含认证限流与 64KB 体积上限）
- [x] **R1-2（前端账号切换）**：`btnLogout` 调用 `google.accounts.id.disableAutoSelect()` 并清理内存 Drive Token；登录页新增「🔄 使用其他 Google 账号」按钮调用 `initTokenClient({ scope: "openid email profile", prompt: "select_account" })` 走 `/api/auth/google-token`，实现账号 A→B 稳定切换
- [x] **R4-1（清理死配置）**：删除 `.env.example`、`deploy/cloudrun.sh` 与 `README.md` 中失效的 `OWNER_EMAIL`、`GOOGLE_SHEET_ID`、`GOOGLE_SHEET_TAB` 说明；移除 `backend/auth.py` 未使用的 `save_user_settings` 导入
- [x] 补充 Batch 1 单元测试（`tests/test_m6_batch1.py`：`google-token` `aud` 错配拒绝、未验证邮箱拒绝、A→登出→B 切换隔离、死配置回归）并更新 `specs/m6-google-auth-cloud-sync/testing.md`

## Batch 2 · 本人增量授权云盘 + Picker/一键建表 + 拉取预览合并（~1.8 人天）
- [x] **R2-1（后端 Drive Token 强校验）**：在 `backend/cloud_sync.py` 实现 `verify_user_drive_token(user_id, access_token)`（60s SHA-256 LRU 短缓存，强制核对 `aud == GOOGLE_OAUTH_CLIENT_ID`、`scope` 含 `drive.file`、**`sub == user["google_sub"]`**），拦截跨账号授权（403）与非 Google 用户
- [x] **R2-2（一键新建表格 + 按 `sheet_auth_mode` 分流读写）**：新增 `POST /api/cloud/create-sheet`（用用户 Token 调用 Sheets API 建表并写 `sheet_auth_mode='user_oauth'`）；`/api/cloud/push`、`/api/cloud/pull/preview`、`/api/cloud/pull` 按 `sheet_auth_mode` 分流（`user_oauth` 强制走 `X-Google-Access-Token` 绝不回退 SA；推送保持 `valueInputOption=RAW`）
- [x] **R2-3（前端增量授权 + Google Picker + 前端 `AUTO_SYNC` 防抖）**：`/api/config` 暴露 `google_picker_api_key` 与 `google_app_id`；前端 `initTokenClient` 传 `hint: ui.user.email` 申请 `openid https://www.googleapis.com/auth/drive.file`（仅存 JS 内存）；接入 Google Picker 选表（无 Key 优雅降级为仅一键建表）与前端 2.5s `AUTO_SYNC` 防抖自动推送
- [x] **R3（拉取预览与精确合并）**：实现只读 `POST /api/cloud/pull/preview` 与 `POST /api/cloud/pull` 的 `mode: "merge" | "replace"`（精确匹配优先级：`id` → `(handle, day)` → `(artist, booth, day)`，合并保留 `bought` 且不删本地独有摊位）；前端拉取前弹窗展示「云端 N 行 vs 本地 M 摊」三选一
- [x] **CSP 最小增量**：按 `design.md` 更新 `backend/server.py` CSP（放行 `apis.google.com` / `docs.google.com` / `oauth2.googleapis.com`，零 `'unsafe-inline'`）
- [x] 补充 Batch 2 单元测试（`tests/test_m6_batch2.py`：`sub` 不匹配 403、`aud` 不匹配 403、一键建表、预览零副作用、合并保留 `bought` 与无 handle 匹配、CSP 回归）并更新 `specs/m6-google-auth-cloud-sync/testing.md`

## Batch 3 · 原子切换、老绑定迁移与下线旧 SA 同步（~1.0 人天）
- [ ] **老绑定平滑迁移**：`backend/db.py` 新增 `user_settings.sheet_auth_mode`（默认 `'legacy_sa'`）；前端对 `'legacy_sa'` 且已有 `google_sheet_id` 的账号保留链接并展示一次性「重新通过 Picker 授权绑定 / 新建表格」迁移引导
- [ ] **非 Google 用户收口**：邮箱/未绑定 Google 用户在云盘面板直接引导本地 CSV 离线导入导出
- [ ] **下线旧逻辑与最小权限（R4-2）**：彻底删除旧版服务账号 Sheets 读写、`_ensure_sheet_verified` 验证码流程与后台 `schedule_user_sheet_push`；无 `X-Google-Access-Token` 严禁回退服务账号；`backend/cloud_sync.py` 服务端 `SCOPES` 收紧至仅保留 `devstorage.read_write`（GCS 持久化零改动）
- [ ] 更新旧单测与补齐迁移/下线回归测试，更新 `specs/m6-google-auth-cloud-sync/testing.md`，合并 `feat/m6-google-auth-cloud-sync` → `test/integration` 提审 Claude 并经主管终审合入 `main`
