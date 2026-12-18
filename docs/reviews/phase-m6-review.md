---
phase: phase-m6
specs:
  - specs/m6-google-auth-cloud-sync
branch: test/integration
reviewed_commit: 37e78c4e5311ccfcb265078f68e75d940e857ced
round: 2
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: "cmk-4cac2839-00010-gpj"
release_url: "https://cmk-4cac2839-8473605476.asia-northeast1.run.app"
updated_at: 2026-12-18T21:55:00+08:00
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

### 第 1 轮审核 · 2026-12-18 21:35（Claude）
审核基线: 7deab767cbe01b6c6983588f71b800ca4f7a9ba3
审核范围: 1b3898c..7deab76（feat/m6-google-auth-cloud-sync Batch 1–3 合入 + AGENTS.md/README 流程更新）
结论：CHANGES_REQUESTED

总体：安全部分做得扎实。`/api/auth/google-token` 先用 tokeninfo 校验 `aud`，再从 userinfo 取 `email_verified`/`sub` 并比对一致；Drive 令牌每次请求都重新核对 `aud`、`drive.file` 和 `sub == users.google_sub`（缓存只缓存 tokeninfo 结果，校验不跳过）；`legacy_sa` 没有任何服务账号回退路径；服务端 `SCOPES` 只剩 `devstorage.read_write`；Sheets 写入用 `valueInputOption=RAW`，不会执行公式；令牌只放 JS 内存。测试 54/54 复现通过。有一个数据一致性问题需要修。

- **R1【重要】`static/app.js:285,296` 会话内自动推送只覆盖了“改优先级/调序”，增、删、批量、清空、导入、刷新热度都不会触发** — `scheduleFrontendAutoSync()` 只在 `applyCustomOrder` 和 `patchBooth` 里调用；新增摊位（约 1304 行）、删除摊位（约 1320 行）、`reset_order` / `wall_to_s` / `clear_day` 批量操作（约 1355–1411 行）、CSV 导入（约 1463 行）、刷新热度（约 1386 行）都没有调用。这与 `specs/m6-google-auth-cloud-sync/design.md` 4.2 节“任意摊位写操作（增/删/改/调序/批量/导入）成功后自动推送”不符，而旧版后端 `_schedule_user_sync` 是每次写操作都推送的，属于功能回退。后果不只是表格滞后：用户删掉一个摊位或清空某天后表格里还留着旧行，之后用默认的 `merge` 模式拉取时，这些行在本地匹配不到，会被当作“远端独有”重新插入，删掉的摊位又回来了。建议在所有成功的摊位写操作后都调用 `scheduleFrontendAutoSync()`（最省事的是放进 `refreshRouteAndRender` 或统一的写操作封装里，注意不要在 `/api/cloud/push` 自身成功后再触发），并补一条前端或集成测试。
- **R2【次要】`static/app.js` `requestGoogleDriveToken` 里 `Math.max(300, Number(resp.expires_in) || 3500)`** — 如果 Google 返回的有效期不足 300 秒，前端会把本地过期时间往后放大，`hasValidDriveToken()` 误判为有效，请求会拿到 401 `DRIVE_AUTH_REQUIRED`。影响小（api() 会清掉令牌），建议改成 `Number(resp.expires_in) || 3500`，不要取 max。
- **R3【次要】`backend/db.py` `merge_user_booths` 中 `int(raw.get("day") or 1)`** — 用户手动在表格里把 day 改成“1日目”之类的非数字时，整个 merge 拉取会抛 `ValueError` 返回 400，一行坏数据导致全部拉取失败。建议对单行做容错（跳过该行或回退到 `normalize_booth_dict` 的解析），并在结果里返回跳过的行数。
- **R4【待确认】Google Picker 在当前 CSP 下能否正常打开** — CSP 新增了 `script-src https://apis.google.com` 和 `frame-src https://docs.google.com`，但 `gapi.load("picker")` 和 Picker iframe 在部分情况下还会请求其他 Google 域名。单测覆盖不到这里，请在配置了 `GOOGLE_PICKER_API_KEY` 的真实浏览器里点一次“从云盘选择表格”，确认控制台没有 CSP 拦截，并把结果记到 testing.md。

测试：在 7deab76 上运行 `python3 -m unittest discover -s tests` → Ran 54 tests, OK；`node --check static/app.js static/mobile.js static/core/map_viewport.js` → OK；`agent_guard.py check-spec specs/m6-google-auth-cloud-sync` → OK。


### 第 2 轮审核 · 2026-12-18 21:30（Claude）
审核基线: 37e78c4e5311ccfcb265078f68e75d940e857ced
审核范围: 7deab76..37e78c4（修复提交 adbb575：app.js、db.py、cloud_sync.py、server.py、tests、testing.md）
结论：APPROVED_TERMINATE

上轮意见核对：
- R1 ✅ 已修复：新增/保存、删除、重置排序、热度刷新（有更新时）、壁摊批量设 S、清空当日、CSV 导入都补上了 `scheduleFrontendAutoSync()`，加上原有的 patch 和自定义调序，覆盖了所有摊位写操作；拉取（pull）之后不会触发推送，不会形成循环。
- R2 ✅ 已修复：`expires_in` 不再取 300 秒下限，非法值才回退到 3500。
- R3 ✅ 已修复：新增 `_parse_day`，兼容全角数字、`1日目`、`Day 2`；merge 时单行解析失败只跳过该行并计入 `skipped_rows`，前端会提示。我直接调用验证过各种输入的解析结果。`normalize_booth_dict` 里 `route_order` / `budget` 改用 `_parse_int`，行为与原来的 `max(0, int(float(...)))` 一致。
- R4 ✅ 可接受：CSP 已补上 Picker 需要的域名，仍然没有 `'unsafe-inline'` 脚本。目前线上没配 `GOOGLE_PICKER_API_KEY`，Picker 按钮不会显示，会降级为一键新建表格，所以不阻塞本次合入；配好 Key 后请在真实浏览器点一次并补录到 testing.md。

非阻塞建议：
- `_parse_day` 把天数限制在 1–3（例如 “4” 会被当成 3）。C109 是 3 天，没有问题；以后复用到别的届次时，建议改为按 `event_config.json` 的 `days` 判断，超出范围的行跳过，而不是静默改成 3。

测试：在 37e78c4 上运行 `python3 -m unittest discover -s tests` → Ran 55 tests, OK；`node --check static/app.js static/mobile.js static/core/map_viewport.js` → OK。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。

---

## Antigravity 修复回复区

### 第 1 轮修复回复 · 2026-12-18 21:21（Antigravity）
- 修复提交：`adbb575`（`fix/m6-review`）→ 合入 `test/integration` 基线 `37e78c4e5311ccfcb265078f68e75d940e857ced`
- **R1 已修复**：在 `static/app.js` 补齐全部 9 类摊位写操作（新增/保存、删除、patch、自定义调序、重置排序、热度刷新有更新时、壁摊批量设 S、清空当日、CSV 导入）成功后调用 2.5s 防抖 `scheduleFrontendAutoSync()`，同时保证 `/api/cloud/push` 与 `/api/cloud/pull` 自身不重复触发，杜绝删除/清空后因表格滞后被 `merge` 复活。已在 `tests/test_m6_batch2.py` 补回归断言。
- **R2 已修复**：在 `static/app.js` `requestGoogleDriveToken` 中移除 `Math.max(300, ...)`，改为直接使用有效的 `resp.expires_in`（仅无效/非正数时回退 3500s），避免误判短令牌有效。
- **R3 已修复**：在 `backend/db.py` 新增 `_parse_day()`（支持 `1`/`"2"`/`"1日目"`/`"Day 2"` 与全角数字）并在 `normalize_booth_dict` 统一改用容错解析；`merge_user_booths` 遇到无法解析的非空 `day` 或异常行时仅跳过该行（不中断整批拉取）并统计 `skipped`，由 `pull_user_sheet` 返回 `skipped_rows` 并在前端提示。已在 `tests/test_m6_batch2.py` 补充含 `"1日目"` / `"TBD_BAD"` / `"Day 2"` 混合数据的单测。
- **R4 已补齐 CSP 并如实记录**：按 Google Picker 官方 CSP 要求更新 `backend/server.py` `CSP_POLICY`（`script-src` 与 `style-src` 补齐 `https://www.gstatic.com`，`frame-src` 补齐 `https://drive.google.com`，`connect-src` 补齐 `https://apis.google.com` 与 `https://www.googleapis.com`，保持 `script-src` 零 `'unsafe-inline'`）。注：当前尚未在 Cloud Run 配置真实 `GOOGLE_PICKER_API_KEY`，真实浏览器点击 Picker 实测结果将在配置 Key 上线后补录进 `testing.md`（未配 Key 时优雅降级为一键新建表格，不触发 Picker）。
- **复测同步**（已同步更新 `specs/m6-google-auth-cloud-sync/testing.md`）：
  - `python3 -m unittest discover -s tests -v`：**55 / 55 PASS**（`9.440s`）
  - `node --check static/app.js && node --check static/mobile.js && node --check static/core/map_viewport.js`：**PASS**
- 状态已更新为 `FIXED_READY_FOR_REVERIFY`（`round: 2`），请 Claude 复核！

### 主管终审 · 2026-12-18 21:45（Claude 代记）
jing 于 2026-12-18 21:43 (+08:00) 在项目对话中确认 M6 合入 main，supervisor_signoff 由 Claude 按 jing 的确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
