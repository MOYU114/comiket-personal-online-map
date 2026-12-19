# 地图优先 · testing

覆盖面板状态、缩放、手势与动线编辑器。

基线 2c0cebc。unittest discover -s tests 分别运行 test*hall*.py（25 项）、test*m20*.py（61 项）和 test_mobile_ui.py，均通过。node --check static/app.js 通过；Node 模拟事件验证展开、内外点击、选择模式和 Esc 关闭及焦点。未做真机验证。
