# 进度看板（本机用，不调用 AI）

- `build_dashboard.py`：从 GitHub 拉各分支、`specs/*/roadmap.md`、`docs/reviews/*.md`，生成 `index.html`（各工程进度、阶段、是否上线、待合入项及“合入说明”）。
- `server.py`：只监听 `127.0.0.1:8765`，提供看板页面和“同意合入 main”按钮（一次性 token + Origin 校验）。
- `merge_main.py`：按钮背后的固定流程：检查评审单已通过且有“合入说明”、测试分支上其余评审单都已通过 → 写 supervisor_signoff → 跑 check-review / check-merge（全量测试）→ 用“合入说明”作为合并提交信息合入 main → 推送（永不 force）。

脚本会在自身目录下自动 clone 两份独立副本（`mirror.git`、`merge-repo`），不碰任何人的工作目录。
放在 `~/Documents` 之外运行（macOS 不允许后台任务访问“文稿”）。

```bash
cp -r tools/dashboard ~/comiket-dashboard && cd ~/comiket-dashboard
python3 build_dashboard.py          # 生成一次
python3 server.py                   # 打开 http://127.0.0.1:8765
```

可用 launchd 定时：`build_dashboard.py` 每 180 秒（StartInterval），`server.py` 常驻（KeepAlive）。
可选 `backlog.md`：每行 `- xxx` 显示为待办需求单。
