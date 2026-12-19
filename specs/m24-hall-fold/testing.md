# M24 · 验证计划

覆盖 320、390、768 和桌面宽度，检查默认收起、重复切换、重绘、点选确认、取消和桌面可见性；执行移动端及场馆回归。

node --check static/core/hall_entrances.js 通过；Node 模拟 DOM 验证默认收起、切换、重绘保留、选点与草稿保护及取消后恢复通过。python3 -B -m unittest discover -s tests -p 分别使用 test_mobile_ui.py、test_hall*.py 通过 5、25 项。已提审（phase-m24）。浏览器 320、390、768 与桌面宽度为合入后人工抽查项。
