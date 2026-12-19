---
phase: phase-m21
specs:
  - specs/m21-booth-selector
branch: test/integration
reviewed_commit: 0de1baae52a10245d63ae576e403e6034cf139e3
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: codex
release_revision: ""
release_url: ""
updated_at: 2026-12-19T11:02:00+08:00
---

# M21 · 二级展位选择、跨日定位与整单回填

`feat/m21-booth-selector` 从主线 `9828032` 接续规划 `42d1382`，本单独立审核 AC1–AC8 的实现，不依赖 M20。实现 `9950968` 在 `test/integration` 的 `9945dd1` 上完成联调，功能分支末次提交补齐验证记录和截图。

## 请重点核对

- 手填、地图、粘贴和分享等入口共用两级草稿。二级确认不写库，切日、跨馆、重选和取消应保留正确的视野与原始输入，显式馆号有歧义时不静默改写。
- 按用户、届次、日期和席位判重。整单回填支持差异选择与撤销，显式编辑不换 ID。Web 与离线端以事务、版本和冲突重读保护原记录，区分写入失败与刷新失败。
- 旧清单不自动推定届次。当前届无记录时，用户可核对整单并按原版本显式确认；未核对前暂停自动推送。接口与模块说明见 `docs/api.md` 和 `docs/design/architecture.md`。

## 验证

- [T01–T19 的实测与证据](../../specs/m21-booth-selector/testing.md)：功能分支及集成分支分别运行 `M21_BROWSER=1 python3 -B -m unittest discover -s tests -q`，各 205 项通过，零跳过。`node tests/test_js_router_parity.js` 对照 11 对路径、9 站、2019 米。
- 使用虚构数据、临时数据库和本地桩。Chrome 覆盖桌面及 320、375、390 像素视口，离线端通过模拟 Capacitor 桥调用真实 SQLite。未测实体手机、系统软键盘、读屏实听及线上服务。固定动线与移日的联合验证随 M20 提审。
