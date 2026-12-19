# 实测记录 · 2026-12-20

基线 deea372，代码提交 8f6ebabd17390434bc09e924ba968f49f59bcd3d。`python3 scripts/agent_guard.py run-tests`：with-pymupdf 45/45（26s），without-pymupdf 45/45（32s）。最终文档提交的 SHA、CI 与集成记录随评审单同步。

`node tests/test_m30_regions.js` 与 `python3 -m unittest discover -s tests -p test_m30_regions.py` 通过。`python3 tests/m30_preview.py <截图目录>` 使用临时 SQLite、真实页面、Chrome 375×812 触屏模拟与 1440×900 桌面。两端カ、オ、エ 12→28→27 格，撤销重做后保存为一条；五站 ID 与路径点一致。双指打断不提交，调整属性、刷新、断网编辑、重连及删除通过。验证独立 a/b 填色及取消 a 后的透明度。修复底部导航遮挡、旧版 M12 独立渲染兼容和触屏入口；未改旧测试。截图不含真实用户数据。

# 测试计划

1. Node 真实格库与历史：中心/边缘、跨区岛、异形空洞、重复、单击、撤销重做；叠层、色值、删除恢复、账号届次地图与离线队列。
2. Python 临时库：校验官方格、跨用户/跨图、增删改、原子失败；标注前后路线一致。回归 M12、15、20、23 和 26。
3. 临时示例服务实测 375×812、1440×900：灰格、多框异形、属性、多优先级半格、查看再编辑各一图。验证缩放平移、双指中断、不透传、刷新、离线编辑与回网。
4. 特性与集成运行 `python3 scripts/agent_guard.py run-tests`，最终特性 SHA 两项 CI verify 成功后执行 `python3 scripts/agent_guard.py check-submit docs/reviews/phase-m30-review.md`。全绿才推送一单。

## Round 1 修复验收计划

- R1：共享内存与真实 IndexedDB 双页异 ID 保存、关页重启，旧回包穿插新增、修改与删除，检查最终服务端和本机。
- R2：两端按钮、粘贴、编辑、外部选位，检查历史和反向互斥；取消与保存后恢复加摊。
- R3：关页后关闭网格联网启动，跨图回放新增和删除，账号和届次隔离，焦点恢复与延迟身份切换。

## Round 1 定向修复实测 · 23d2341d238c1903d05376a581e9776273ab82d2

- 初始 e3f9892 两个离线实例保存 a、b，重启 refresh 零上传，开原图仅 b。修复后 `node tests/test_m30_regions.js` 通过：并发写、延迟确认期间同 ID 更新/删除与异 ID 新增、跨用户/届次隔离、退出后迟到响应、旧 v1 队列兼容。
- `python3 tests/m30_preview.py <截图目录>` 通过：Chrome 临时账号两页共享真实 IndexedDB，离线并发新增两条，全部关页再联网，网格关闭即同步；延迟回包时另一页删除和新增，再次离线删增、关页重开，服务端和持久快照均为预期两条，待发清空。
- 1440×900 及 375×812 触屏模拟：添加按钮、粘贴预填、编辑、地图加摊、外部选位和动线入口互斥；拒绝后撤销/重做恢复原范围，取消和保存后均可加摊，摊位表单反向阻止区域草稿。原 12→28→27 格和 5 站路线回归通过。
- 最终特性与集成双环境 `python3 scripts/agent_guard.py run-tests`、远端两项 verify 及 `check-submit` 的 SHA 与结果见原评审单复审回复。
