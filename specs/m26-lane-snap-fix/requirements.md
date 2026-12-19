# M26 Lane Snap Fix

## 目标
修复 editor 的岛间过道、途经点吸附和摊位接入坐标，使 e123、e7、w12 共用最新 `booth_cells_C109.json` 与 nav mesh 几何。

## 范围
- Liang–Barsky 障碍只覆盖摊位格本身及真实墙/设施障碍，不覆盖岛间过道。
- 途经点可吸附到 nav mesh 的所有可走边，包括岛间中间泳道。
- `nav_graph`、`aisle_xy`、`snapPoint` 使用同一份最新坐标源；14 号等终点落在摊位朝向过道一侧。
- 增加三馆几何回归测试与手机 375、桌面 1440 评审截图。

## 非目标
本单不修改 venue 路网规则、入口/出口或通行规则；如评审范围检测涉及 venue 文件，在评审单 `scope_exempt` 说明。整单完成后再提审。

## 验收标准
1. 三馆每个相邻岛组之间至少存在一条可走 nav edge，灰色分隔带不进入 booth cells 或 obstacles。
2. 随机落在中间泳道的途经点均能 `snapPoint(...).snapped === true`，不产生 free 点。
3. 摊位吸附点到对应 `aisle_xy` 的距离在阈值内，且 14 号吸附到 8 号格朝向过道一侧的真实 nav edge。
4. `run-tests`、`check-submit` 通过，评审单 READY_FOR_REVIEW，禁止合入 main。
