# M2 · Task Roadmap

- [x] 升级 `scripts/fetch_maps.py` 支持 PDF → SVG 纯矢量无损底图导出（`PyMuPDF` `text_as_path=True` + 移除冗余位图 `<image>` 与未引用 `<defs>`，支持 `--local-pdf-dir` 与官网下载）
- [x] 生成并验证 `e123.svg`、`e7.svg`、`w12.svg` 纯矢量底图资源，移除旧 PNG 降级位图，更新 `data/event_config.json` 并确认与 `backend/coords.py` 零坐标偏移（`<image preserveAspectRatio="none" width="1800" height="1270">`）
- [x] 新增 `static/core/map_viewport.js` 原生 SVG `viewBox` 缩放平移引擎（0.85×～12.0×），并在 `static/app.js` / `static/styles.css` 彻底移除 CSS `transform: scale()` 与 `will-change: transform`
- [x] 校准 `focusPointOnMap`、滚轮缩放、按钮缩放、单指拖拽/多指让权接口（`window.zoomAround` / `window.panByPx`）、LOD 线宽与图钉比例（支持 0.85×～12×），并为 `backend/server.py` 静态 SVG 启用 Gzip 传输压缩（降幅 > 80%）
- [x] 补充 `tests/test_vector_map.py`（6 项端到端与 Node `viewBox` 数学单测）并同步更新 `specs/m2-vector-map/testing.md`
