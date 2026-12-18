# 设计：M14 `m14-circle-csv-import`

## 1. 模块
- 新增 `backend/catalog_csv.py`：
  - `detect_format(raw_bytes) -> "comiket_checklist" | "planner" | "generic"`
  - `decode(raw_bytes) -> str`（Header 编码优先，否则 UTF-8-SIG → cp932 → euc_jp）
  - `parse_checklist(text, event_config, cells) -> ImportPreview`
  - `parse_generic(text, column_map) -> ImportPreview`
- `ImportPreview`：`rows[]`（每行含标准字段 + `status: ok|booth_unresolved|day_mismatch` + `source_line`）、`colors[]`、`event_name`、`event_mismatch: bool`、`column_map`。
- 新接口：`POST /api/booths/import-preview`（返回 ImportPreview，不入库）；确认后前端把（可能被用户修改过的）行提交给现有 `/api/booths/import-csv` 或新增 `/api/booths/import-rows`（JSON 行数组，复用同一合并/覆盖逻辑）。
- 前端离线（Android App，`static/core/data_provider.js`）需要同构实现：建议把换算逻辑写成 `static/core/catalog_csv.js`，Python 与 JS 共用 `tests/fixtures/` 下同一组样例做黄金测试（参照 M3 golden vectors 做法）。

## 2. 关键换算
- 曜日 → day：`{weekday(date) : day for day in event_config.days}`，`火` → 1；找不到时 `status=day_mismatch`，预览里让用户选。
- 展位：`block = to_half_width(ブロック名)` 但保留片假名/平假名原样；格库 `cells` 的 key 为 `<map_id>:<block>:<number>`（如 `e123:イ:1`，值里带 `hall`、`a`/`b`/`ab` 坐标）；地区 `東` 依次查 `e123`、`e7`，`西` 查 `w12`，命中即得到馆号与 `a/b` 坐标；a/b 由第 22 列决定，同社团（シリアル番号或サークル名+执笔者）同时有 0 和 1 → `ab`。
- 色号映射默认值存于前端常量，用户修改后写入 `user_settings.catalog_color_map`，下次导入沿用。

## 3. 通用 CSV 列名别名（不分大小写、去空格）
| 标准字段 | 别名示例 |
| :--- | :--- |
| artist | 画师, 作者, 執筆者名, ペンネーム, artist, author |
| circle | 社团, サークル名, サークル, circle |
| day | 日期, 参加日, 日目, 曜日, day |
| booth | 展位, スペース, 配置, booth, space |
| priority | 优先级, 優先度, 色, priority |
| links | 链接, URL, X, Twitter, pixiv |
| notes / memo | 备注, メモ, 補足, notes, memo |
匹配不上的列在预览中显示下拉框让用户指定或忽略。
