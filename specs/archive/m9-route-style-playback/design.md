# M9 · 动线视觉升级与恒速镜头跟随模拟（Issue 1 & Issue 2）— 详细设计

## 1. 模块架构

```mermaid
flowchart TD
    Route["ui.route.steps\n(全天跨馆路线)"] --> Engine["static/core/route_playback.js\n纯逻辑引擎（支持 Node 单测）"]
    Engine -->|"sampleRouteArrows()"| Render["static/app.js renderMap()\nnon-scaling-stroke + 2x Halo + 均匀箭头 + 三态着色"]
    Engine -->|"buildPlaybackTimeline()\nPlaybackController"| SimLoop["requestAnimationFrame 循环\n恒速移动 + 600ms 停顿 + 跨馆事件"]
    SimLoop -->|"lerpToWorldPoint()"| VP["static/core/map_viewport.js\nSVG viewBox 平滑镜头跟随"]
    UserPan["鼠标拖拽/滚轮/触控手势\napp.js + mobile.js"] -->|"notifyMapUserInteraction()"| SimLoop
    SimLoop -->|"followPausedByUser=true"| Recenter["#btnSimRecenter\n「回到当前位置」"]
```

## 2. Issue 1 · 动线渲染设计
1. **CSS 自定义属性（`static/styles.css` + `static/mobile.css`）**：
   - 桌面默认：`--route-stroke-px: 4px; --route-halo-px: 8px;`
   - 移动端（`@media (max-width: 768px)`）：`--route-stroke-px: 5px; --route-halo-px: 10px;`
   - `.route-halo` / `.route-line` 强制 `vector-effect: non-scaling-stroke;`，删除 `.route-anim` 的 `stroke-dasharray` 和 `@keyframes dashFlow`。
2. **三态样式类**：
   - `.route-seg--visited`：主线 `#94a3b8`，`opacity: 0.52`，箭头浅灰蓝；
   - `.route-seg--next`：主线 `#f97316`（亮橙高亮），`stroke-width: calc(var(--route-stroke-px) + 1.2px)`，halo `calc(var(--route-halo-px) + 2.4px)`，`opacity: 0.98`，箭头亮橙；
   - `.route-seg--upcoming`：主线 `#2563eb`，`opacity: 0.88`，箭头标准蓝。
   - **渲染顺序**：按 `visited → upcoming → next` 顺序输出 SVG 路径，确保高亮的“下一段”始终压在最上层不被其他段遮挡。
3. **均匀方向箭头采样（`sampleRouteArrows(pts, spacingWorld = 82)`）**：
   - 计算折线总长度 `L`，在距起终点保留 `margin = 20` 单位的前提下，每隔 `spacingWorld` 采样一点及切线角度 `atan2(dy, dx) * 180 / Math.PI`；短段（`L >= 28`）至少在中点 `L / 2` 放置 1 个箭头。
   - 每个箭头用 `<g class="route-arrow route-arrow--{state}" transform="translate(x,y) rotate(deg)"><g class="pin-anchor-scale"><path d="M -5.5 -4 L 5 0 L -5.5 4 L -2.6 0 Z" /></g></g>` 渲染，既随缩放自动 LOD 不糊图，又有白色描边清晰可见。

## 3. Issue 2 · 恒速回放与镜头跟随设计
1. **时间线构建（`buildPlaybackTimeline(route, opts)`）**：
   - 输入全天 `route.steps`，过滤出带 `corridor_pts`（`map_id` 为 `e123`/`e7`/`w12`）的可绘制步骤；
   - 每步包含：
     - `stepIndex`, `order`, `boothId`, `mapId`, `hall`, `booth`, `artist`
     - `pts`: 世界坐标数组 `[{x, y}, ...]`
     - `segLens`, `totalDist`
     - `dwellMs`: 默认 `600`（约 0.6 秒）
   - 状态推进 `controller.tick(dtMs)`：
     - 处于 `moving` 时：`dist += (dtMs / 1000) * baseSpeed * speedMultiplier`；超过当前步 `totalDist` 则切入 `dwelling`（停顿 `dwellMs` 并触发 `onArrive(step)`）；
     - 处于 `dwelling` 时：累计 `dwellElapsed += dtMs`，达到 `dwellMs` 后进入下一步；若下一步 `mapId !== currentMapId`，触发 `onMapChange(nextMapId, nextStep)`；全部步完成则进入 `finished`。
2. **`MapViewport.lerpToWorldPoint(xWorld, yWorld, targetScale, alpha)`**：
   - 按 `alpha ∈ (0, 1]` 对当前 `viewBox` 中心 `(cx, cy)` 与当前缩放倍率 `curScale`（若当前已高于 `targetScale` 则保持 `curScale` 不拉远，除非显式传 `forceScale=true`）进行线性/指数平滑插值，更新 `vb`、执行 `_clampViewBox()` 与 `apply()`。
3. **双端「自动跟随」开关与手动接管**：
   - 状态：`autoFollow`（布尔，手机/PC 均默认 `true`，由 `#chkSimFollow` 控制条开关自由切换）、`followPausedByUser`（布尔，默认 `false`）。
   - 当用户进行鼠标拖拽、滚轮缩放、按钮缩放（`+`/`-`/`1:1`）或移动端触控平移/双指捏合时，调用 `window.notifyMapUserInteraction()`：
     - 若播放中且 `autoFollow && !followPausedByUser`，则置 `followPausedByUser = true`，显示 `#btnSimRecenter`（「🎯 回到当前位置」）；
     - 点击 `#btnSimRecenter` 后置 `followPausedByUser = false` 并立即隐藏该按钮，镜头平滑拉回当前行进点。
   - 若用户关闭「自动跟随」开关，则直接停止镜头跟随且不弹出「回到当前位置」提示；再次打开时立即恢复跟随。
4. **DOM 与无内联事件约束**：
   - 所有新增按钮（`#btnSimPlayPause`, `#btnSimStop`, `.sim-speed-btn[data-speed]`, `#chkSimFollow`, `#btnSimRecenter`）均使用 `addEventListener` 绑定，零内联 `onclick=`；
   - `static/mobile.js` 的 `isOverlayControl()` 白名单新增 `.sim-control-bar` 与 `.sim-recenter-btn`，防止触控事件吞掉按钮点击。
