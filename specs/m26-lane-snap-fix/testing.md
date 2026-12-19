# M26 Testing

## 当前基线
- worktree：`~/comiket-worktrees/feat-m26-lane-snap-fix`
- 分支：`feat/m26-lane-snap-fix`
- 基线：`origin/main` `0db1eede30cd13b5af9c33e3b3337d64728190bd`

## 已执行
- `python3 scripts/build_nav_graph.py --event C109 --verify`
  - e123: nodes=856, edges=1282, islands=178, walls=8, blocked=6
  - e7: nodes=362, edges=535, islands=67, walls=2, blocked=1
  - w12: nodes=586, edges=887, islands=142, walls=2, blocked=4
  - 结果：VERIFY OK，三馆保持单连通且 0 edge collision。
- `python3 -m unittest discover -s tests -p 'test_m26_lane_snap_fix.py' -q`：3/3 OK。
- 浏览器截图命令已尝试，但当前 worktree Node 环境缺少 `playwright` 模块，未能生成 375/1440 截图；因此不可提审，待依赖环境恢复后补采集。

## 待执行
- Python 全量 `run-tests`
- `check-submit`
- 手机 375 / 桌面 1440 截图
