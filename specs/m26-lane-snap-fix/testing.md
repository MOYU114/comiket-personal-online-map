# M26 Testing

## 当前基线
- worktree：`~/comiket-worktrees/feat-m26-lane-snap-fix`
- 分支：`feat/m26-lane-snap-fix`
- 基线：`origin/main` `0db1eede30cd13b5af9c33e3b3337d64728190bd`

## 已执行
- `python3 scripts/build_nav_graph.py --event C109 --verify`
  - e123: nodes=261, edges=395, islands=178, walls=8, blocked=6
  - e7: nodes=163, edges=209, islands=67, walls=2, blocked=1
  - w12: nodes=166, edges=232, islands=142, walls=2, blocked=4
  - 结果：VERIFY OK；但仍需补 M26 专项断言确认岛间边和吸附行为。

## 待执行
- Python 全量 `run-tests`
- `check-submit`
- M26 三馆几何、随机吸附、aisle 距离阈值
- 手机 375 / 桌面 1440 截图
