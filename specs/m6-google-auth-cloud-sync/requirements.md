# M6 · Google 登录账号切换与云盘同步重构 · 需求文档

> 更新：2026-12-18（已按主管拍板定稿：尚无历史存量用户，**彻底替换并下线**原共享服务账号 Sheets 同步与验证码归属流程，不做兼容保留）。
> 遵循 `specs/README.md` 的 Spec-Driven 流程：本目录完整维护 `requirements.md`、`design.md`、`roadmap.md`、`testing.md`。

## 1. 背景与最终产品定位

1. **Google 登录用户**：
   - 登录认证与云盘授权解耦：登录只做 GIS ID Token 身份校验，且必须支持稳定切换不同 Google 账号；
   - 使用云盘同步时，由用户本人触发**增量 OAuth 授权**（`https://www.googleapis.com/auth/drive.file`，非敏感范围），通过 Google Picker 绑定或一键新建属于自己的表格并读写，**彻底移除共享服务账号邮箱共享与验证码归属验证**。
2. **非 Google / 邮箱登录 / 未授权用户**：
   - 无需任何云盘配置，直接使用 **PC / 手机本地 CSV 离线导入导出**。
3. **服务端持久化（GCS）**：
   - 继续仅用于服务端 SQLite 快照备份（`devstorage.read_write` 最小权限），不再承担任何跨用户 Google Sheets 读写职责。

## 2. 问题与需求清单

| 编号 | 需求 | 现状 / 问题 | 最终目标 | 优先级 |
| :--- | :--- | :--- | :--- | :--- |
| **R1 (P1)** | 稳定切换 Google 账号 | 登出未调 `disableAutoSelect()`，无“使用其他账号”入口，单账号浏览器下基本锁死原账号 | 登出调用 `disableAutoSelect()`，登录页提供「使用其他 Google 账号」入口（`prompt=select_account`），退出后可稳定切换任意账号并隔离数据 | **高** |
| **R2 (P2/P3)** | 彻底替换为本人增量授权云盘（`drive.file` + Picker） | 原方案共用服务端 Service Account 读写所有用户表格，既要手填邮箱共享又存在 Confused Deputy 安全面 | **直接删除**服务账号 Sheets 读写与 `CMK-` 验证码流程；Google 用户按需触发本人 `drive.file` 增量授权 + Picker 选表/一键建表；非 Google 用户直接引导至本地 CSV 导入导出 | **高** |
| **R3 (P4)** | 云端拉取前预览与防误删确认 | `/api/cloud/pull` 直接 `replace_user_booths` 整表覆盖，易误删本地数据 | 拉取前预览「云端 N 行 vs 当前本地 M 摊」，提供 **覆盖 / 合并 / 取消** 三选一（与 CSV 导入语义及本地优先原则对齐） | **中** |
| **R4 (P5/P6)** | 清理死配置与收紧服务端最小权限 | `.env.example` 残留失效的 `OWNER_EMAIL` / `GOOGLE_SHEET_ID` / `GOOGLE_SHEET_TAB`；`auth.py` 残留未使用导入；`cloud_sync.py` 服务端 `SCOPES` 多出 `spreadsheets` 与 `drive.file` | 删除所有死配置与未使用导入；服务端 `SCOPES` 收紧至仅保留 `devstorage.read_write`（仅 GCS 备份） | **中** |

## 3. 验收标准
- **R1**：浏览器登录账号 A → 退出 → 通过「使用其他 Google 账号」切到账号 B，Cookie、头像与摊位完全切换隔离；
- **R2**：Google 用户一键授权 `drive.file` 后通过 Picker 绑定/新建表格并成功推送与拉取；邮箱用户/未授权用户云盘面板直接引导本地 CSV 离线导入导出；原服务账号 Sheets 同步与验证码代码已彻底移除；
- **R3**：拉取前明确展示行数对比，支持覆盖/合并/取消，取消零副作用；
- **R4**：`.env.example` / `README.md` / `auth.py` 零死配置死导入；服务端 `SCOPES` 仅含 `devstorage.read_write`；既有安全护栏（严格 CSP、防公式注入、全量 `escapeHtml`）零退化。

## 4. 非目标
- 不改变 GCS SQLite 快照持久化逻辑（`pull_db_from_gcs` / `push_db_to_gcs` / `schedule_gcs_backup`）。
- 不保留旧版共享服务账号 Google Sheets 同步兼容路径。
