# 测试文档：M18

| 编号 | 用例 | 期望 |
| :--- | :--- | :--- |
| T18-1 | 虚构昵称 `サンプル🐾C109 1日目(火)東1【ア31ab】` | day=1，booth=`東1 ア-31ab`，map_id=e123 |
| T18-2 | 虚构推文 `◎貴方のサークル「サンプル堂」は、火曜日 東地区 東１ホール ア31ab に配置されました。` | 同上 + circle=`サンプル堂` |
| T18-3 | `東1[ア31ab]` / `東1(ア31ab)` / `東1ア31ab` / `東1 ア-31 ab` | 均为 `東1 ア-31ab` |
| T18-4 | 西馆、東7 同类写法；只写区块的写法 | 正确识别；多馆同名区块给出“请确认展馆” |
| T18-5 | 日期写法：`1日目` / `火曜日` / `12/29` / `DAY1` | 均为 day=1 |
| T18-6 | Python 与 JS 跑同一组 fixtures | 0 差异 |
| T18-7 | 粘贴识别 → 选优先级 → 保存（不访问 X） | 摊位入库、坐标正确、地图半格高亮 |
| T18-8 | 认不出展位 | 显示“在地图上点选”，名字保留 |
| T18-9 | 分享参数 `#share_text=...`（iOS 快捷指令）与 `?share_text=...`（Android PWA） | 自动填入并识别，地址栏 hash / query 参数被 `history.replaceState` 立即清除，且不破坏其他参数 |
| T18-10 | fxtwitter 404 / 超时（mock） | 422 / 504 与明确文案 |
| T18-11 | 安全回归：escapeHtml、无内联 onclick、fixtures 无真实账号 | 通过 |
| T18-12 | 跨届星期、歧义格库、无日期、链接与账号中的伪展位、旧 Safari 正则兼容 | 不硬编码日程、不猜馆号、不使用后行断言 |
| T18-13 | 替换粘贴内容、手改字段、切换模式、快速保存 | 不残留旧推断，不覆盖手改值，不发送原文 |

执行命令：`python3 -m unittest discover -s tests -v`

## 执行记录
- **日期**：2026-12-19（分支 `feat/m18-manual-paste-import`，基线 `origin/main` `fd11e0b`）
- **测试命令**：
  - `python3 -m unittest discover -s tests -v`（全量 119 项通过，含 `tests/test_m18_manual_paste_import.py` 新增 7 组用例及 `tests/fixtures/booth_text_cases.json` 20 组 Python/JS 同构黄金样例、T18-1~T18-13 全覆盖）
  - `node --check static/core/booth_text_parser.js static/core/x_parser.js static/app.js`（全部通过）
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m18-manual-paste-import`（全部 OK）
- **新增回归**：
  - `tests/test_m18_manual_paste_import.py`：Python/JS 黄金样例 0 差异、跨届星期换算、歧义格库「请确认展馆」、无日期返回 `null`、旧 Safari 零正则后行断言、`GET /api/booth-cells` gzip 接口、fxtwitter 422/504 明确文案、不访问 X 的粘贴保存闭环、`manifest.json` `share_target` 与 `docs/ios-share-shortcut.md`、CSP 零内联事件与 `escapeHtml` / `safeHttpUrl` 校验。

### Round 2（合并 `origin/main` `5b55935` + R1/R2 修复）
- **日期**：2026-12-19（分支 `feat/m18-manual-paste-import`，合并最新 `origin/main` `5b55935` 含 M14）
- **测试命令**：
  - `python3 -m unittest discover -s tests -v`（全量 **125 / 125 OK**，含 M14 全部 5 项测试与 M18 8 项测试）
  - `node --check static/app.js static/core/booth_text_parser.js static/core/x_parser.js`（全部通过）
  - `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m18-manual-paste-import`（全部 OK）
  - `git merge-tree --write-tree origin/main HEAD`（零冲突）
- **Round 2 新增回归**：
  - `test_share_hash_and_search_ingestion_and_cleanup`：通过 Node `vm` 实测 `captureShareTargetParams()` 解析 `#share_text` / `#share_url` 与 `?share_title` / `?share_text` 并立即调用 `history.replaceState` 清除分享参数，同时保留无关 query / hash。
  - `test_manifest_share_target_and_ios_shortcut_doc`：断言 `docs/ios-share-shortcut.md` 使用 `/#share_text=` 模板并如实说明 `#` 片段不发往服务器、Android PWA `share_target`（GET）会经过服务器访问日志。
