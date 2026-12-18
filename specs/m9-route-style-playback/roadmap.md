# M9 · 动线视觉升级与恒速镜头跟随模拟（Issue 1 & Issue 2）— Task Roadmap

- [x] Spec 四件套落盘（`specs/m9-route-style-playback/`）
- [x] 新增 `static/core/route_playback.js`（均匀箭头采样 + 恒速跨馆时间线控制器）
- [x] 扩展 `static/core/map_viewport.js` 新增平滑镜头跟随 `lerpToWorldPoint()`
- [x] 升级 `static/app.js`、`static/index.html`、`static/styles.css`、`static/mobile.css`、`static/mobile.js`（Issue 1 固定像素线宽/2× Halo/实线箭头/三态 + Issue 2 播放控制条/逐摊停顿气泡/双端自动跟随开关/手动暂停与回到当前位置/跨馆自动切页）
- [x] 编写单元测试 `tests/test_route_style_playback.py` 并运行全量回归测试
- [x] 更新 `testing.md` 并推送 `feat/m9-route-style-playback`
