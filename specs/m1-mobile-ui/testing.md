# M1 · 测试文档

## 1. 测试用例清单
| 编号 | 场景 | 验收要点 | 状态 |
| :--- | :--- | :--- | :--- |
| T1-1 | 桌面端 1440×900 回归 | 移动端控件在 `>= 768px` 全部隐藏，双栏布局、工具栏、弹窗均无样式回归 | 通过 |
| T1-2 | 手机竖屏 390×844 布局 | 紧凑单行顶栏 + 侧滑工具抽屉；底部 3 Tab（地图/动线/清单）切换隔离面板无双重滚动；安全区 `env(safe-area-inset-bottom)` 适配 | 通过 |
| T1-3 | 底部抽屉交互 | 手机端 `.map-popover` 切换为固定底部 Bottom Sheet，带拖拽指示条、下滑关闭、大尺寸优先级按钮、现场「已买」打卡按钮、编辑与外链 | 通过 |
| T1-4 | 多点触控手势 | `static/mobile.js` `createGestureEngine` Node 单测覆盖单指平移、双指捏合围绕中点缩放与双击 `1x ↔ 2.8x` 切换，且优先对接 `window.MapViewport` | 通过 |
| T1-5 | PWA & 安全校验 | `/manifest.json`（`application/manifest+json`）、`/icon.svg`（`image/svg+xml`）、`/mobile.css`、`/mobile.js` 返回 200 并携带完整安全响应头；零内联 `onclick=`；`node --check` 通过 | 通过 |

## 2. 实测记录（分支 `feat/m1-mobile-ui`）

### 2.1 执行命令
```bash
python3 scripts/agent_guard.py check-branch \
  && python3 scripts/agent_guard.py check-privacy \
  && python3 scripts/agent_guard.py check-spec specs/m1-mobile-ui \
  && python3 -m unittest discover -s tests -v \
  && node --check static/app.js \
  && node --check static/mobile.js
```

### 2.2 实测结果摘要
- `agent_guard.py check-branch`: `[agent_guard] OK (check-branch)`（分支 `feat/m1-mobile-ui`）
- `agent_guard.py check-privacy`: `[agent_guard] OK (check-privacy)`
- `agent_guard.py check-spec specs/m1-mobile-ui`: `[agent_guard] OK (check-spec)`
- `python3 -m unittest discover -s tests -v`: **Ran 33 tests in 6.013s — OK**（含新增 `tests/test_mobile_ui.py` 4 组测试：PWA 与静态资源安全头校验、`index.html` 移动元标签与结构校验、严格 CSP 零内联事件校验、`mobile.js` 语法与 Node 多点触控手势引擎单测 `GESTURE_TESTS_OK`）
- `node --check static/app.js && node --check static/mobile.js`: 退出码 `0`（无语法错误）

## 3. Round 2 评审修复复测记录（分支 `fix/phase-1-review` → `test/integration`）
- 修复 Claude 第 1 轮评审 **R2**（`static/app.js` 鼠标拖拽指针监听忽略 `pointerType === "touch"`，防止触屏笔记本/平板上从 `.map-pin` 起手拖拽被 `mobile.js` 截断后导致 `dragState.activePointers` 泄漏）与 **R3**（`static/mobile.js` Bottom Sheet「标记已买」按钮补齐 `catch (err)` 并通过 `window.showToast` 反馈失败原因）。
- `tests/test_mobile_ui.py` 新增 `test_touch_pointer_isolation_and_bought_error_toast` 回归用例。
- 全量复测：`python3 -m unittest discover -s tests -v` → **44 / 44 PASS**（`7.628s`）；`node --check static/app.js static/mobile.js static/core/map_viewport.js` → 退出码 `0`。
