# fix-nav-and-daily-regions 测试记录

## 计划
- Python 全量 unittest（PyMuPDF 可选依赖两种环境）。
- Node JS 核心回归：e123 横道、e7 斜道提取/投影/SVG、区域按天 outbox、缓存头。
- 真 Chrome 375px 与 1440px：1日目染色、切 2日目隔离、切回保留；東7 斜道显示和吸附。

## 执行记录
- 路网生成：python3 scripts/build_nav_graph.py --verify，四馆单连通且 0 碰撞；待最终提交后补 commit、CI Run ID 和浏览器结果。
- 双环境门禁：待执行。
