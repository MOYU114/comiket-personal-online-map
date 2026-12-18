# M6 · Google 登录账号切换与云盘同步重构 — 详细设计（v2 修订版）

> 选型结论：**采用 Google 用户本人增量授权（`drive.file` + Picker / 一键建表）并平滑替换下线旧版共享服务账号 Google Sheets 同步**；非 Google 用户走本地离线 CSV 导入导出。
> 本版已补齐：账号切换 OAuth 校验方案、Drive Token `hint` + 后端 `sub`/`aud` 强校验、无断档迁移与批次顺序、Google Picker 配置与降级、拉取合并精确规则、以及 CSP 最小增量清单。

---

## 1. Google 账号稳定切换设计（R1 — 修正 GIS 按钮限制）

> **为什么 GIS `renderButton` 不行**：Google Identity Services 按钮不支持 `prompt=select_account` 参数，单账号浏览器下会固定渲染“以 xxx 继续”；而 `initTokenClient` 返回的是 `access_token`，不是 ID Token，不能直接交给 `/api/auth/google`。

- **登出清理**：
  - `btnLogout` 调用 `POST /api/auth/logout` 后，立即调用 `window.google?.accounts?.id?.disableAutoSelect?.()`，并清空内存中的 `ui.googleDriveToken = null` 与 `ui.googleDriveTokenExp = 0`。
- **显式「使用其他 Google 账号」通道（新增 `POST /api/auth/google-token`）**：
  1. 前端在标准 GIS 按钮下方新增次按钮 **「🔄 使用其他 Google 账号」**；
  2. 点击调用 `google.accounts.oauth2.initTokenClient({ client_id, scope: "openid email profile", prompt: "select_account", callback })`，强制拉起 Google 账号选择弹窗（即便 Chrome 仅登录 1 个账号也能点「使用其他账号」）；
  3. 前端将拿到的短期 `access_token` 发送至新增端点 `POST /api/auth/google-token`（受与 `/api/auth/google` 相同的速率限制与 `MAX_AUTH_BODY_BYTES` 保护）；
  4. **后端双接口强制校验**（`backend/auth.py` 新增 `verify_google_access_token(access_token)`）：
     - 第一步：`GET https://oauth2.googleapis.com/tokeninfo?access_token=...` → 强制校验 **`aud == GOOGLE_OAUTH_CLIENT_ID`**（防止第三方 OAuth App 令牌混用）、`exp` 未过期；
     - 第二步：`GET https://openidconnect.googleapis.com/v1/userinfo`（`Authorization: Bearer <access_token>`）→ 读取 `sub`、`email`、`email_verified`（必须为 `true`）、`name`、`picture`；
  5. 复用与 `login_or_register_google_user` 相同的内部账户绑定/建号逻辑 `_login_or_register_google_identity(info)`（含 Gmail 归一化匹配与未验证邮箱防抢注清空旧密码/旧会话），签发本站 `cmk_session`。

---

## 2. 本人增量授权云盘架构（R2 — `hint` + 后端 `sub`/`aud` 强校验）

### 2.1 防账号错位机制（登录账号 A ≠ 授权 Drive 账号 B）
- **前端约束**：点击「授权我的 Google 云盘」时，必须传入 `hint: ui.user.email`，且 `scope` 为 `"openid https://www.googleapis.com/auth/drive.file"`（带 `openid` 确保 `tokeninfo` 必含 `sub`），引导 Google 优先选中当前登录账号。
- **后端强制核对（`backend/cloud_sync.py` 新增 `verify_user_drive_token(user, access_token)`）**：
  1. 若当前登录用户没有 `google_sub`（邮箱注册且未绑定 Google），直接返回 `403` 引导使用本地 CSV；
  2. 调用 `GET https://oauth2.googleapis.com/tokeninfo?access_token=...`（按 `sha256(token)` 做 60 秒内存短缓存，LRU 上限 512，避免连续 `preview -> pull` 重复打 Google）；
  3. 强制校验三项全部满足：
     - `aud == GOOGLE_OAUTH_CLIENT_ID`；
     - `scope` 空格拆词后包含 `https://www.googleapis.com/auth/drive.file`；
     - **`sub == user["google_sub"]`**（确保授权云盘的 Google 账号与当前登录本站的 Google 账号完全一致！若不一致返回 `403`：「授权的 Google 账号与当前登录账号不一致，请用当前账号重新授权」）。
- **Token 生命周期**：短期 `access_token`（~1 小时）**仅存前端 JS 内存**，绝不写入 `localStorage`、SQLite 或 GCS；通过请求头 `X-Google-Access-Token` 传给后端，401/过期时前端清空内存 Token 并提示一键重新授权。

### 2.2 Google Picker 配置与无 Key 优雅降级
- **环境变量**（新增可选配置，均非敏感前端公开标识，不涉及密钥）：
  - `GOOGLE_PICKER_API_KEY`（GCP Console 限制 Referrer 的浏览器 API Key，用于加载 Google Picker）；
  - `google_app_id`：直接从 `GOOGLE_OAUTH_CLIENT_ID.split("-")[0]` 提取项目编号，无需额外环境变量。
  - `/api/config` 新增返回 `google_picker_api_key` 与 `google_app_id`。
- **两种绑定路径**：
  1. **✨ 一键新建我的 Comiket 表格**（**零 Picker Key 依赖，任何环境均可用**）：后端携带已校验的用户 Token 调用 `POST https://sheets.googleapis.com/v4/spreadsheets` 创建新表（含 `booths` 工作表与表头）并写入 `user_settings.google_sheet_id`；
  2. **📂 从云盘选择已有表格（Google Picker）**：当 `GOOGLE_PICKER_API_KEY` 已配置时可用；选中后回调 `fileId` 保存为 `google_sheet_id`，同时 Google 自动赋予本应用对该单文件的 `drive.file` 权限（无需共享给服务账号、无需验证码）。若未配置 `GOOGLE_PICKER_API_KEY`，界面隐藏/置灰 Picker 按钮并提示「可一键新建专属表格」。
- **非 Google / 未授权用户**：云盘弹窗直接展示本地离线 CSV 导入/导出快捷按钮，不显示服务账号共享步骤。

---

## 3. 拉取前预览与精确合并规则（R3）

- 新增只读端点 `POST /api/cloud/pull/preview`（需 `X-Google-Access-Token` + `sub` 校验）：读取远端表格有效行数 `remote_rows` 与当前本地 SQLite 摊位数 `local_rows`，零写副作用。
- `POST /api/cloud/pull` 接收 JSON `{ "mode": "merge" | "replace" }`（默认 `"merge"` 防误覆盖）：
  - **`mode == "replace"`**：调用 `replace_user_booths` 整表替换为远端数据；
  - **`mode == "merge"` 精确合并规则**：
    1. **行匹配优先级**（仅在当前 `user_id` 范围内）：
       - 优先按精确 `id` 匹配（若远端 `id` 已属于当前用户）；
       - 其次按 `(lower(handle), day)` 匹配（与 `upsert_user_booth` 一致，需 `handle` 非空）；
       - 兜底按 `(lower(artist), lower(booth), day)` 匹配（覆盖无 `@handle` 的企业摊或手填摊位，避免重复插入）。
    2. **字段冲突策略**：
       - 已匹配行：远端非空文本/坐标/预算字段更新本地；`links` 做按 URL 去重合并（远端新链接前置）；**`bought` 取逻辑或（`local.bought OR remote.bought`）**，防止把现场已打卡「已买」的摊位误刷回未买；
       - 未匹配的本地摊位：**原样保留**；
       - 未匹配的远端摊位：生成用户隔离新 ID 插入。
- 推送端点 `POST /api/cloud/push` 继续强制使用 `valueInputOption=RAW` 防止公式注入。

---

## 4. 无断档切换、并存期分流、AUTO_SYNC 处理与老绑定迁移方案

### 4.1 新旧同步并存期（Batch 2）按 `sheet_auth_mode` 分流
- **严禁先删后建**：Batch 1 绝不删除旧服务账号同步；Batch 2 上线新 OAuth 同步时与旧 SA 模式并存，按 `user_settings.sheet_auth_mode` 严格分流：
  - **`sheet_auth_mode == 'user_oauth'`**（所有经 Picker / 一键建表新绑定的用户）：`push` / `pull/preview` / `pull` **强制要求**合法 `X-Google-Access-Token` + `sub == user.google_sub` 校验，**严禁回退使用服务账号**；
  - **`sheet_auth_mode == 'legacy_sa'`**（仅限 Batch 2 过渡期内未迁移的存量绑定）：若请求未带 `X-Google-Access-Token`，临时沿用原 SA + `_ensure_sheet_verified` 逻辑，保证 Batch 2 期间零功能断档；一旦用户在前端完成一次 OAuth 重新授权绑定，立即升级为 `'user_oauth'`。
- **Batch 3 原子下线**：待 Batch 2 全量验证通过后，Batch 3 正式删除 `legacy_sa` 执行分支与 `_ensure_sheet_verified`，所有请求统一要求 `X-Google-Access-Token`，并收紧服务端 `cloud_sync.SCOPES` 为仅 `["https://www.googleapis.com/auth/devstorage.read_write"]`。

### 4.2 删除后台服务账号推送后的 `AUTO_SYNC` 与 `_schedule_user_sync` 处理
- **后端 `_schedule_user_sync(uid)` 收口**：
  - Batch 3 移除后端 `schedule_user_sheet_push(uid)` 调用后，`_schedule_user_sync(uid)` 精简为**仅触发 `schedule_gcs_backup()`**（服务端不持有长期用户 Drive Token，不再在后台越权推 Sheets）。
- **前端 `AUTO_SYNC` 勾选框新语义（会话内前端防抖自动推送）**：
  - 保留 `user_settings.auto_sync_sheet` 偏好设置与云盘弹窗内的 `AUTO_SYNC` 勾选框，文案更新为：**「会话内自动推送（已授权云盘时，每次编辑后自动同步到我的表格）」**；
  - 前端在任意摊位写操作（增/删/改/调序/批量/导入）成功后，若 `ui.cloudStatus.auto_sync_sheet && ui.cloudStatus.sheet_auth_mode === 'user_oauth'`：
    - 若当前内存持有未过期的 `ui.googleDriveToken`：执行 **2.5s 前端防抖** 自动调用 `POST /api/cloud/push`；
    - 若未授权或 Token 已过期：**静默暂停自动推送**（绝不突然弹窗打断用户浏览），仅在云盘按钮/弹窗状态徽标处显示温和提示「自动同步已暂停：请点击重新授权 Google 云盘」。

### 4.3 存量绑定平滑迁移（`legacy_sa` → `user_oauth`）
- `user_settings` 新增列 `sheet_auth_mode TEXT NOT NULL DEFAULT 'legacy_sa'`（新建 OAuth 绑定写入 `'user_oauth'`）；
- Batch 3 切换后，若检测到已有用户存在 `google_sheet_id != ''` 且 `sheet_auth_mode == 'legacy_sa'`：
  - 保留其 `google_sheet_id` 链接展示（不清空丢失表格地址），弹窗顶部显示迁移提示条：「云盘同步已升级为本人 Google 授权，请点击 **「重新通过 Picker 授权原表格」** 或 **「新建表格」** 完成一次性迁移」；
  - 迁移完成即更新 `sheet_auth_mode = 'user_oauth'`。

---

## 5. CSP 最小增量清单（`backend/server.py`）

保持 `script-src` **严禁 `'unsafe-inline'` 与 `'unsafe-eval'`**：

| 指令 | 现有值 | M6 最小增量后 | 用途说明 |
| :--- | :--- | :--- | :--- |
| `script-src` | `'self' https://accounts.google.com/gsi/client` | `'self' https://accounts.google.com/gsi/client https://apis.google.com` | 加载 Google Picker loader (`apis.google.com/js/api.js`) |
| `frame-src` | `https://accounts.google.com/gsi/` | `https://accounts.google.com/gsi/ https://docs.google.com` | 承载 Google Picker 选文件弹窗 iframe |
| `connect-src` | `'self' https://accounts.google.com/gsi/` | `'self' https://accounts.google.com/gsi/ https://oauth2.googleapis.com` | GIS OAuth Token Client 令牌交互 |
| 其他指令 | 保持不变（`style-src`、`img-src`、`base-uri`、`frame-ancestors 'none'`、`form-action 'self'`） | 保持不变 | 零安全降级 |

---

## 6. GCP 与线上部署清单（Batch 2/3 上线前必检）

1. **启用 GCP API**（在项目 `gen-lang-client-0596707027` 中确认已启用）：
   - **Google Sheets API**（`sheets.googleapis.com`）— 读写与一键新建表格；
   - **Google Picker API**（`picker.googleapis.com`）— 云盘选文件弹窗（若启用 Picker）。
2. **OAuth 同意屏幕与客户端检查**：
   - 确认 OAuth 同意屏幕发布状态为 **Production（正式版 / 已发布）**，避免 7 天测试期 Token 过期或仅限测试用户；
   - 确认 Scope 列表已包含 `openid`、`email`、`profile` 与非敏感范围 **`https://www.googleapis.com/auth/drive.file`**；
   - 确认 Web OAuth Client 的 **Authorized JavaScript origins** 包含线上 Cloud Run 域名及本地开发地址（`http://127.0.0.1:8780`、`http://localhost:8780`）。
3. **配置可选 Picker API Key**：
   - 在 GCP Credentials 创建浏览器 API Key，设置 **HTTP Referrer 限制**（仅允许线上 Cloud Run 域名与本地调试地址）及 **API 限制**（仅勾选 `Google Picker API`）；
   - 将该 Key 写入 Cloud Run 环境变量 `GOOGLE_PICKER_API_KEY`（未配置时自动降级为仅「一键新建表格」，不影响部署）。
4. **Cloud Run 环境变量终态（Batch 3 后）**：
   - 仅保留 `GCS_BUCKET`、`ALLOW_REGISTRATION`、`GOOGLE_OAUTH_CLIENT_ID`、可选 `GOOGLE_PICKER_API_KEY`；零个人数据、零 `OWNER_EMAIL`、零 `GOOGLE_SHEET_ID`。
