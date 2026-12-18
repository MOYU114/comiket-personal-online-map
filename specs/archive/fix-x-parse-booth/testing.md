# 测试文档：`fix-x-parse-booth`

| 编号 | 用例 | 期望 |
| :--- | :--- | :--- |
| TX-1 | 昵称 `サンプル🐾C109 1日目(火)東1【ア31ab】` | day=1，booth=`東1 ア-31ab`，map_id=e123 |
| TX-2 | 推文 `◎貴方のサークル「サンプル堂＆テストー」は、火曜日 東地区 東１ホール ア31ab に配置されました。` | 同上 + circle=`サンプル堂＆テストー` |
| TX-3 | `東1[ア31ab]` / `東1(ア31ab)` / `東1ア31ab` / `東1 ア-31 ab` | 均为 `東1 ア-31ab` |
| TX-4 | 西馆、東7 同类写法 | 正确识别 |
| TX-5 | fxtwitter 404（mock） | 返回明确文案，不出现「上游服务请求失败」 |
| TX-6 | fxtwitter 超时（mock） | 返回「暂时连不上」文案 |

执行命令：`python3 -m unittest discover -s tests -v`

## 执行记录
2026-12-19 · 实现 `d03f93098af95238274efe98beb4890c16df57ed`（基线 `6dbe5f5`），全量 `python3 -m unittest discover -s tests -v` 111/111。
`python3 -m unittest discover -s tests -p test_x_parse_booth.py` 3/3。
TX-1–6：16 组 Python/Node 黄金输入（含合并原文、官方格反查和社团名原字形）、来源顺序、HTTP 404/403 响应体、超时与断网 mock。西1 あ-12a 依 C109 格库纠正为西2。未访问真实账号。
最终分支 SHA 及集成回归见 `docs/reviews/phase-fix-x-parse-booth-review.md`。
