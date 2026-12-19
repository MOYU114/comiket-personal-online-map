# M22 清单合并与插队排序 · 测试记录

[需求](requirements.md) · [设计](design.md) · [路线图](roadmap.md)

## 测试计划

| 用例 | 覆盖 |
| --- | --- |
| 插队顺延 | 第 5 站移到第 2 位，其余站顺延且无空洞 / 重复；与 `route_groups.move` 结果一致 |
| 首尾 | 移到第 1 位 / 第 N 位；越界（0、N+1、非整数）拒绝并提示 |
| 跨天 | 全部日程视图下其它日期行不可插队，`apply` 二次校验 |
| 已买项 | 已买站与相连锁链不给目的地、顺序控件禁用，勾选仍可打卡 |
| 确认动线 | 改序自动进入草稿、`ui.route` 不变、撤销 / 取消 / 确认生效流程 |
| 三处同步 | 合并表 `#N`、弹窗当前位置、`#popMoveTo` 选项同一 `steps` |
| 浏览器实测 | 1440px Web + 375px Capacitor SQLite 离线桥接截图 |

## 执行命令

```bash
python3 -B -m unittest discover -s tests -q
node tests/m22_list_merge_order.js
M20_BROWSER=1 python3 -B -m unittest discover -s tests -q
M20_SCREENSHOTS=specs/m22-list-merge-order/design node tests/m20_browser.js
M22_SCREENSHOTS=specs/m22-list-merge-order/design node tests/m22_browser.js
python3 scripts/agent_guard.py check-privacy
python3 scripts/agent_guard.py check-spec specs/m22-list-merge-order
```

## 实测记录

（待实现后填写：commit、命令、通过项数、新增回归用例与截图文件名）
