# M39 · testing

2026-12-20：保留原树修改 6408666，合并 main 3fe4f59 后在 cb3208a486 运行 `python3 scripts/agent_guard.py run-tests`，with-pymupdf 47 模块通过（61s），without-pymupdf 47 模块通过（68s），含 M20/M29、南馆、通行规则和离线测试。40 摊 500ms 不放宽，以特性 SHA 的 CI 为准。

其后新增缺图南馆先于真实半格、旧门请求不调用优化器两项专项，调整 PWA 同届 ID 和 Web 汇总读取；须重新运行 `python3 -m unittest discover -s tests -p 'test_hall*.py'` 与双环境全量，核对最终 SHA 的 CI。以下为历史记录。

baa4e97 的 Actions 50572706098 双环境失败。修复后 python3 unittest 定向 20/20（5.267s）：M20 group_cost 全部及空列表解锁、M23 双端半格、M29 全部、Android SQLite、planner strict/custom。全量由协调员串行执行。

宪章取消门成本：M20 改用真实前站 P 复现断路，保留 800m 双转场、84m 回退及锁链后续重排；调整站距仍检验 25/90/105 分钟边界。M29 首段省 1 分钟、末站不再离场，75/76 分钟停留分跨高峰两侧，核对预览、确认、重开和导出。跨图复用原同图草稿，不从跨图空路径取点。Android 两站验证正距离，完成一站后只剩同一首末站，距离为零。

计划：双端对照空、单站、同图、多次跨馆与旧请求；检查真实障碍、R3、M29、导出和偏好隔离。浏览器 375/1440 验证无门与切图。COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests，保留 40 摊 500ms。尚未执行。

基线 3149f4e。新增空单、单站、双端往返跨图、旧参数忽略、资源移除场景。Python AST 静态检查无报错。黄金样本刷新和专项命令被钩子取消，未确认通过；待双环境 CI 和协调员本机严格全量，500ms 不变。

## 2026-12-20 动线编辑 409 回归

实现提交 d51079d05746f1f967a7f264f6defe70f44ef1d9。后端统一使用已存票种与有效起终点计算 edit.version，空票种读取已确认 am 方案后，真实 HTTP GET /api/route、连续 POST /api/route/preview（包含 visits 与 controls）和 POST /api/route/confirm 均返回 200，确认后重读仍为 am 且途经点保留。专项命令 python3 -m unittest tests.test_m37_route.UserOrder.test_saved_am_route_edit_with_empty_ticket_keeps_one_context 通过。
