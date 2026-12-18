# 接口文档（REST API）

后端是零依赖的 Python HTTP 服务（`backend/server.py`）。写接口要求 `Content-Type: application/json`，登录态通过 HttpOnly Session Cookie 传递。

## 公开接口（无需登录）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/healthz`, `/api/health` | 健康检查与 GCS 持久化状态 |
| `GET` | `/api/config` | 届次配置、入口列表、优先级定义与登录能力配置 |
| `GET` | `/api/booth-cells` | 官方摊位格库与预计算岛块外框（支持 `?map_id=e123\|e7\|w12&event=C109` 与 gzip 缓存） |
| `GET` | `/api/auth/me` | 当前登录态与用户信息 |
| `POST` | `/api/auth/register` | 邮箱注册并下发 Session Cookie |
| `POST` | `/api/auth/login` | 邮箱密码登录 |
| `POST` | `/api/auth/google` | 校验 Google ID Token 登录或自动注册 |
| `POST` | `/api/auth/google-token` | 使用 Google Access Token 登录或自动注册 |
| `POST` | `/api/auth/logout` | 注销当前 Session |

## 个人数据接口（需登录，按 `user_id` 严格隔离）

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `POST` | `/api/auth/password` | 设置或修改登录密码 |
| `GET` | `/api/booths` | 读取当前用户的全部摊位 |
| `POST` | `/api/booths` | 新增，或按 `@handle + day` 合并更新摊位 |
| `PATCH` | `/api/booths/<id>` | 局部更新优先级、勾选、预算、已买状态或备忘 |
| `DELETE` | `/api/booths/<id>` | 删除指定摊位 |
| `POST` | `/api/booths/batch` | 批量操作（`wall_to_s`、`clear_day`、`reset_order`；以及按 `booth_ids` 定向的 `set_priority`、`set_bought`、`remove_from_route`、`add_to_route`） |
| `POST` | `/api/booths/import-csv` | 导入 CSV 文本（覆盖或合并） |
| `POST` | `/api/booths/refresh-heat` | 通过 X 公开接口批量补全画师热度数据 |
| `GET` | `/api/route` | 计算路线（参数：`day`、`entry`、`mode`、`ticket`） |
| `POST` | `/api/route/order` | 保存自定义路线顺序并返回重算后的路线 |
| `POST` | `/api/coords/resolve` | 解析展位号对应的展馆与地图坐标 |
| `POST` | `/api/x/parse` | 抓取 X 链接或从文本中提取摊位信息 |
| `GET` | `/api/export/markdown` | 导出 Obsidian Markdown 清单 |
| `GET` | `/api/export/csv` | 下载 CSV |

## 云盘同步接口（需登录）

`push` / `pull` / `pull/preview` / `create-sheet` 需要在请求头 `X-Google-Access-Token` 中携带用户本人的 `drive.file` 授权 Token，后端会校验其 `sub` 与当前登录用户一致。

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/cloud/status` | GCS 持久化状态与当前用户的表格绑定信息 |
| `POST` | `/api/cloud/settings` | 保存工作表名、自动同步开关等设置 |
| `POST` | `/api/cloud/create-sheet` | 在用户本人云盘中新建 Comiket 表格并绑定 |
| `POST` | `/api/cloud/push` | 推送当前清单到绑定的表格 |
| `POST` | `/api/cloud/pull/preview` | 预览从表格拉取的差异 |
| `POST` | `/api/cloud/pull` | 从表格拉取（合并或覆盖） |
