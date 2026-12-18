# M2 · Task Roadmap

- [ ] 升级 `scripts/fetch_maps.py` 支持 PDF → SVG 矢量底图导出与清晰度/体积对比评估
- [ ] 生成并验证 `e123`、`e7`、`w12` 无损底图资源，确认与 `backend/coords.py` 零坐标偏移
- [ ] 重构 `static/app.js` 缩放平移引擎为原生 SVG `viewBox`（移除 CSS `transform: scale()`）
- [ ] 校准 `focusPointOnMap`、滚轮缩放、按钮缩放、LOD 线宽与图钉比例（支持 1×～12×）
- [ ] 输出缩放前后对比验证记录并同步更新 `specs/m2-vector-map/testing.md`
