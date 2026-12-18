# 设计：M18 `m18-manual-paste-import`

## 1. 解析器（Python / JS 同构）
- 预处理：`to_half_width` → 把 `【】「」『』[]()（）` 换成空格（社团名提取在换空格之前先做）→ 删除紧邻 `東/西 + 数字` 的 `ホール`、`館`，以及 `東地区`/`西地区` → 合并空白。
- 展位正则：`(?P<area>東|西)\s*(?P<hall>[1-7])?\s*[-ー]?\s*(?P<block>[ア-ンあ-んA-Za-z])\s*[-ー]?\s*(?P<num>\d{1,2})\s*(?P<half>ab|a|b)?`；无馆号时按区块查 M8 格库 `cells` 的 `<map_id>:<block>:<number>`。
- 输出：`{day, hall, map_id, booth, circle, artist, handle, links[], sources: {field: line_no}, warnings: []}`；字段缺失即为 `null`。
- 黄金样例：`tests/fixtures/booth_text_cases.json`（输入文本 → 期望输出），Python 单测与 Node 单测各跑一遍。

## 2. 前端
- `static/core/booth_text_parser.js`（无 DOM 依赖，可被 Node 测试直接 `require`）。
- 「添加摊位」弹窗：顶部 `textarea#pasteInput`（`input` 事件防抖 200ms 触发识别），下方识别结果卡片（复用编辑表单字段）；展位识别成功时调用 M12 的半格高亮预览；失败时按钮「在地图上点选展位」→ 进入 M15 `add` 模式并带回结果。
- 分享目标：启动时读取 `share_title/share_text/share_url` 查询参数，填入 `#pasteInput` 后立即 `history.replaceState` 清掉查询参数。

## 3. 后端
- `parse_comiket_metadata` 按第 1 节改造；`fetch_and_parse_x_url` 抛 `XFetchError`；`server.py` 映射 422/504。

## 4. 图片识别（P2）
- 动态 `import()` Tesseract.js 与 `jpn` 语言包（放 `static/vendor/`，不走 CDN，满足 CSP）；识别文本直接写入 `#pasteInput`。
