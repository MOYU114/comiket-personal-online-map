# 测试文档：M14

| 编号 | 用例 | 期望 |
| :--- | :--- | :--- |
| T14-1 | UTF-8 チェックリスト，`火`/`東`/`ア`/`31`/`0` | day=1，booth=`東1 ア-31a`，坐标精确 |
| T14-2 | 同社团 a、b 两行 | 合并为 `ab` 一条 |
| T14-3 | Shift_JIS 文件（Header 指定） | 正确解码 |
| T14-4 | 无 Header 的 cp932 文件 | 自动识别解码 |
| T14-5 | `UnKnown` 记录 | 预览中标记「展位没找到」，可补填后导入 |
| T14-6 | 色号 1–4 / 0 / 9 | 默认映射 S/A/B/C/B，用户改映射后生效并记住 |
| T14-7 | Header 届次 ComicMarket108，当前 C109 | 预览提示届次不一致 |
| T14-8 | 通用表格（中文列名） | 自动对应；未知列可手动指定 |
| T14-9 | 无 X 账号手动添加 | 可保存、可规划路线；同日同展位同社团不重复 |
| T14-10 | 原标准 CSV 导入 / 公式注入防护 | 全部回归通过 |
| T14-11 | Python 与 JS 解析结果一致 | 黄金测试 0 差异 |

执行命令：`python3 -m unittest discover -s tests -v`

## 执行记录
2026-12-19 · 实现 `5f7b6ad3241e369e68a76cd1a01c53c89a63e58f`，基线 `bbd1ca2`。
`python3 -m unittest discover -s tests -p test_m14_catalog.py` 5/5；`python3 -m unittest discover -s tests -v` 116/116；`node --check static/app.js` 通过。
T14-1–11：合成 UTF-8 BOM、Shift_JIS/CR、无头 CP932、中文表和标准表 5 组 Python/Node 黄金结果一致；含 a/b、合并、跨日、色号保存、手动映射、预览不落摊位、确认入库、无 X 去重与编辑、公式防护、SQLite 离线规划。未提供真实导出文件，附加列仅提取 HTTP(S) 链接。未做可选反向导出。
最终分支 SHA 和集成回归见 `docs/reviews/phase-m14-review.md`。

补测 `55322ccd0b644ddedea760c5f664b578434a0496`：相同命令专项 5/5、全量 116/116。两种编码均确认入库，补填待定展位后在线及离线均定位到 b 半格并进入路线。架构和接口已同步。

变基复验（基线 `origin/main` `fd11e0b`，基于 `95bcf43`）：`python3 -m unittest discover -s tests -v` 全量 117/117 通过（含 `test_m14_catalog.py` 5/5）；`node --check static/app.js static/core/catalog_csv.js static/core/data_provider.js` 全部通过；`python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m14-circle-csv-import` 全部通过。
