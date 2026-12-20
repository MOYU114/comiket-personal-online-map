# M36 本机离线草稿 · testing

计划：旧版、同版、未知/错版、未来版，切号重试、分日分活动、区域与停留字段往返。检查四馆缓存和移动资源；python3 scripts/agent_guard.py run-tests，保留 40 摊 500ms。

实现 4ef727f。python3 scripts/agent_guard.py run-tests 双环境通过。COMIKET_PERF_STRICT=1 python3 -m unittest discover -s tests -p test_nav_mesh_routing.py -k performance_benchmark 40 摊 <500ms 通过。NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m36_browser.js 首次登录等待超时，等待 boot 后重跑通过：逆序草稿实际预览、账号活动日期隔离、未来版保护。test_m36_assets.py 验证三馆及合成南馆移动复制；正式南馆 SW 待 B。merge-tree 与 76c8190 无冲突。

## v3 扩展

Chrome 验证本机先画、身份隔离、变图重拼、断网清单顺序与版本保护。严格 500ms 与双环境全量回归。
