# M2 · 测试文档

## 1. 测试用例清单
| 编号 | 场景 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T2-1 | 8×/12× 高倍放大清晰度 | 底图线条、假名/数字摊位号、图钉与路径边缘锐利无像素发糊（100% 纯矢量 `<path>`、零 `<image>` 嵌入位图、零 CSS `transform: scale()`） | ✅ 通过 |
| T2-2 | 坐标对齐回归 | `東1 ア-04ab`、`東2 ス-27ab`、`東7 I-13ab`、`西1 ひ-04a` 落点与原位置误差 < 0.3%（B4 原始纵横比 `1.416341` vs `1800/1270 = 1.417323`，配合 `preserveAspectRatio="none"` 误差 `0.000%`） | ✅ 通过 |
| T2-3 | 锚点缩放精度 | 鼠标滚轮/双指围绕指定摊位缩放（2.5× / 10× / 12× 限幅）时，光标世界坐标漂移 `< 1e-6` | ✅ 通过 |
| T2-4 | 聚焦与动画兼容 | `focusPoint` 精准居中、路线动画黄点 `#travelerDot` 随 `pinScale` 自适应缩放、重置 `1:1` 视图正常、`window.zoomAround`/`window.panByPx` 兼容 M1 触控手势 | ✅ 通过 |

## 2. 纯矢量底图实测数据（C109 官方 B4 PDF → 纯 SVG）
| 地图 ID | 输出文件 | 原始 B4 `viewBox` | 矢量 `<path>` 数 | 嵌入位图 `<image>` | 磁盘体积（Raw） | HTTP Gzip 传输体积 | 压缩率 |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| `e123` | `static/maps/e123.svg` | `0 0 1031.81 728.504` | 16,301 | 0 | 4,866.6 KB | 570.8 KB | 88.3% |
| `e7` | `static/maps/e7.svg` | `0 0 1031.81 728.504` | 9,831 | 0 | 3,027.3 KB | 711.3 KB | 76.5% |
| `w12` | `static/maps/w12.svg` | `0 0 1031.81 728.504` | 14,092 | 0 | 4,076.7 KB | 511.8 KB | 87.4% |

- 纵横比核验：官方 B4 PDF `1031.81 / 728.504 = 1.416341`，与旧 `1800×1270`（`1.417323`）天然差异仅 `0.069%`；`static/app.js` 中 `<image href="/maps/*.svg" x="0" y="0" width="1800" height="1270" preserveAspectRatio="none" />` 映射到 `[0..1800]×[0..1270]` 后，与既有 PNG 及 `backend/coords.py` 归一化坐标系保持 **0.00% 坐标偏移**。
- 回归锚点坐标验证：
  - `東1 ア-04ab` → `e123 / 東1 (95.8%, 59.5%)`（`shutter`）
  - `東2 ス-27ab` → `e123 / 東2 (66.1%, 31.1%)`（`island`）
  - `東7 I-13ab` → `e7 / 東7 (27.1%, 31.3%)`（`island`）
  - `西1 ひ-04a` → `w12 / 西1 (15.2%, 45.8%)`（`island`）
- 传输与缓存优化：`backend/server.py` 对 `image/svg+xml` 静态资源返回 `Content-Type: image/svg+xml`、`Cache-Control: public, max-age=86400`，并支持 `Accept-Encoding: gzip` + `Vary: Accept-Encoding` 内存缓存压缩，将单张矢量底图首屏传输降至 `512–711 KB`。

## 3. 自动化测试与门禁执行记录
- 分支：`feat/m2-vector-map`
- 执行命令：
  ```bash
  python3 scripts/agent_guard.py check-branch
  python3 scripts/agent_guard.py check-privacy
  python3 scripts/agent_guard.py check-spec specs/m2-vector-map
  python3 -m unittest discover -s tests -v
  node --check static/app.js
  node --check static/core/map_viewport.js
  ```
- 测试结果：**35/35 全部通过**（既有 29 项 + `tests/test_vector_map.py` 新增 6 项，含纯矢量 XML/SVG 完整性校验、坐标对齐回归、SVG 去位图净化单测、Node.js `MapViewport` `viewBox` 锚点缩放/12×限幅/平移/聚焦/LOD 单测、零 CSS `transform: scale()` & 严格 CSP 校验、HTTP `image/svg+xml` + Gzip 实测）。

## 4. Round 2 评审修复复测记录（分支 `fix/phase-1-review` → `test/integration`）
- 修复 Claude 第 1 轮评审 **R1**（`static/core/map_viewport.js` 新增 `_meetMetrics(viewW, viewH)`，按 SVG 默认 `preserveAspectRatio="xMidYMid meet"` 计算实际缩放 `k = Math.min(rect.width / viewW, rect.height / viewH)` 与上下/左右留白偏移 `offsetX/offsetY`，修正 `screenToWorld`、`panByPx`、`zoomAround` 在手机竖屏及超宽屏下的坐标与平移换算）。
- `tests/test_vector_map.py` 补齐 `375×640` 竖屏舞台（竖向拖动 `-100px` 精确移动 `vb.y +480.0`，误差 `< 0.01`；围绕 `(120, 260)` 缩放 `2.0×` 锚点世界坐标漂移 `< 1e-4`）及 `1600×635` 横向留白舞台锚点单测。
- 全量复测：`python3 -m unittest discover -s tests -v` → **44 / 44 PASS**（`7.628s`）；`node --check static/app.js static/mobile.js static/core/map_viewport.js` → 退出码 `0`。
