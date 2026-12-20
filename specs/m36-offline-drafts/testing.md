# M36 本机离线草稿 · testing

计划：旧版、同版、未知/错版、未来版，切号重试、分日分活动、区域与停留字段往返。检查四馆缓存和移动资源；python3 scripts/agent_guard.py run-tests，保留 40 摊 500ms。

实现 4ef727f。python3 scripts/agent_guard.py run-tests 双环境通过。COMIKET_PERF_STRICT=1 python3 -m unittest discover -s tests -p test_nav_mesh_routing.py -k performance_benchmark 40 摊 <500ms 通过。NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m36_browser.js 首次登录等待超时，等待 boot 后重跑通过：逆序草稿实际预览、账号活动日期隔离、未来版保护。test_m36_assets.py 验证三馆及合成南馆移动复制；正式南馆 SW 待 B。merge-tree 与 76c8190 无冲突。

## v3 扩展

9f36860 后续：`python3 -m unittest discover -s tests -p test_m36_assets.py` 2 项通过（SQLite ResourceWarning）：资源复制、真实路网手绘控制点与途经点 7 分钟停留、旧几何弃用、新站追加、隔离键与未来版。`node --check` 六个变动 JS 通过。浏览器专项被 Hook 取消，未重试；375/1440、真实 IDB 冷启动、切号迟到、缺图和 M37 联调未验。严格性能及本地全量另行安排。

## M31 + M32 合并验证

c124f31 解四冲突，88e1bba 合 3fe4f59。`python3 -m unittest discover -s tests -p test_m36_assets.py` 2 项通过（SQLite ResourceWarning），含四馆正式资源和手绘途经。`NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m36_merged_browser.js` 首次重复请求未带同一账号头，改经 api 后 375/1440 通过：南馆缺图仍列三摊、东馆两站、本地首画、同参单请求实际延迟 20825/21004ms、模拟切日换号及编辑中迟到、手绘停留 7 分钟、旧版及未来草稿保护。41d5fe7 另加票种及缺图缓存保护；该提交新专项与 `python3 scripts/agent_guard.py run-tests` 串行任务结果待确认，读取任务输出被钩子取消。M37 联调、远端 CI 待验，不提审。

## 基于 64f2e28 的收尾计划

核对 M31 启动及慢请求、M30 双标签区域回放、M32 受控缺图、M29 手绘停留和四馆移动资源。补充同一登录页签断网刷新，无计划时按清单，存在计划时回放，票种变化时重建，编辑中迟到响应无效。运行 375/1440 浏览器、双环境全量、隐私、Spec 与提交门禁。
