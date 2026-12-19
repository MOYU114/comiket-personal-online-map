# 测试计划

1. Node 真实格库与历史：中心/边缘、跨区岛、异形空洞、重复、单击、撤销重做；叠层、色值、删除恢复、账号届次地图与离线队列。
2. Python 临时库：校验官方格、跨用户/跨图、增删改、原子失败；标注前后路线一致。回归 M12、15、20、23 和 26。
3. 临时示例服务实测 375×812、1440×900：灰格、多框异形、属性、多优先级半格、查看再编辑各一图。验证缩放平移、双指中断、不透传、刷新、离线编辑与回网。
4. 特性与集成运行 `python3 scripts/agent_guard.py run-tests`，最终特性 SHA 两项 CI verify 成功后执行 `python3 scripts/agent_guard.py check-submit docs/reviews/phase-m30-review.md`。全绿才推送一单。
