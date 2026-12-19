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

## 门禁阻塞
- 当前 `run-tests --env current --no-record` 未通过：既有 `test_hall_api.py`、`test_hall_routing.py`、`test_m3_android_offline.py` 的距离期望因 nav mesh 新增中间泳道发生变化；`test_m20_phase3.py` 的横向边标签断言也需适配新增 h:65.2 线。
- 因全量测试未绿且缺少 Node `playwright`，尚未创建 READY_FOR_REVIEW 评审单，也未提交 test/integration；不合 main。

