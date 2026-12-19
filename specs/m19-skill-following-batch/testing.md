# 测试文档：M19

| 编号 | 用例 | 期望 |
| :--- | :--- | :--- |
| T19-1 | 虚构关注列表 HTML 夹具（含重复卡片） | 提取昵称/账号/简介，按账号去重 |
| T19-2 | 页面出现限流文字 | 立即停止，写进度文件 |
| T19-3 | 默认配置 | 滚动 3–6 秒、主页 8–15 秒、每 20 个暂停 60–120 秒、上限 2,000 / 150 |
| T19-4 | filter_candidates 跑 M18 黄金样例 | 结果一致 |
| T19-5 | 生成的 CSV | 现有导入流程无错导入 |
| T19-6 | 隐私 | 夹具与样例只含虚构账号 |

执行命令：`python3 -m unittest discover -s tests -v`（JS 部分用 Node 实跑）

## 执行记录

- **分支与基线**：`feat/m19-skill-following-batch`（基于 `origin/feat/m18-manual-paste-import` `72fd8a9`，复用 M18 `static/core/booth_text_parser.js`）
- **新增测试**：`tests/test_m19_skill_following_batch.py`（7 个用例，覆盖 T19-1~T19-6 及 `/api/skills/comiket-x-research?format=zip` 打包下载与独立解压执行）+ 虚构夹具 `tests/fixtures/following_list_sample.html`
- **全量回归**：`python3 -m unittest discover -s tests -v` → **Ran 126 tests in 40.747s — OK**（含 M10 / M18 / M19 全部通过）
- **JS 语法校验**：`node --check docs/skills/comiket-x-research/scripts/extract_following.js docs/skills/comiket-x-research/scripts/filter_candidates.mjs` → **exit 0**
- **门禁校验**：`python3 scripts/agent_guard.py check-branch && check-privacy && check-spec specs/m19-skill-following-batch` → **全部 OK**
