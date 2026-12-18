---
phase: phase-2
specs:
  - specs/archive/m0-governance
  - specs/m3-android-offline
  - specs/m4-gps-nav
  - specs/m5-realtime-reroute
  - specs/m8-official-booth-cells
  - specs/m9-route-style-playback
branch: test/integration
reviewed_commit: 63610717fea21465c588ac62b4d75c65ca44d06c
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T22:24:00+08:00
---

# Phase 2 独立评审单（Archive 机制 + M8 官方 PDF 精确摊位格 + M9 动线视觉与恒速跟随 + M3/M4/M5 集成）

## 1. 提审范围（已合入 `test/integration` · `reviewed_commit: 6361071`）
1. **Spec 归档机制（`chore/specs-archive`）**：
   - 建立 `specs/archive/`，将已合入 `main` 的 `m0-governance`、`m1-mobile-ui`、`m2-vector-map`、`m6-google-auth-cloud-sync` 迁入归档；
   - 更新 `AGENTS.md`、`specs/README.md`、`scripts/agent_guard.py`（`resolve_spec_dir` 自动兼容 `specs/<feature>` 与 `specs/archive/<feature>`）及 `tests/test_agent_guard.py`（同时保留 `phase-m0-fix` 的 `GIT_*` 环境变量隔离修复）。
2. **Issue 3 · 官方 PDF 摊位格精确建模与 `a/b` 拆分（`feat/m8-official-booth-cells`）**：
   - `scripts/build_booth_cells.py` 通过 PyMuPDF 从官方 C109 B4 PDF 提取全部 **4,701 格**（`e123=2,187`、`e7=1,014`、`w12=1,500`）落盘至 `data/booth_cells_C109.json`，涵盖非标准列、物理シャッター凹槽、单格壁 `ア-25/71` 及 `東7 A-01..18` 斜边四边形，按 5 类实际走向拆分 `a/b/ab`；
   - 改造 `backend/coords.py`（及 M3 同构 `static/core/coords.js`）为 O(1) 查表，未命中降级估算返回 `exact: False`；`backend/db.py` 保留 2 位小数精度并在读取时自动升级旧坐标；前端 `static/app.js` / `static/styles.css` 标注「估算位置」；
   - `scripts/verify_booth_cells.py` 核对 4,701 格全量半格包含与 34 组重点抽检（`errors=0`），消除旧公式平均 `15.16 px` / 最大 `439.71 px` 误差。
3. **Issue 1 & Issue 2 · 动线视觉升级与恒速镜头跟随模拟（`feat/m9-route-style-playback`）**：
   - Issue 1：`vector-effect: non-scaling-stroke` 固定屏幕线宽（PC `4px/8px`、手机 `5px/10px` 2× 白色 halo），去除细虚线，新增实线均匀方向箭头（`sampleRouteArrows`）与三态分层（已走变浅 / 下一段高亮 / 待走蓝线）；
   - Issue 2：新增 `static/core/route_playback.js` 恒速跨馆回放控制器（移除 2.4–7.5s 压缩，固定地图距离速度），支持播放/暂停/继续/0.5×/1×/2×/停止、逐摊 ~0.6s 停顿浮标、PC/手机双端「自动跟随」开关、`MapViewport.lerpToWorldPoint` 平滑跟随、手动拖拽/缩放暂停并显示「🎯 回到当前位置」按钮、跨馆自动切页续播。
4. **M3 / M4 / M5 集成与同构对齐**：
   - 按序合入 `feat/m3-android-offline`、`feat/m4-gps-nav`、`feat/m5-realtime-reroute`；
   - 同步 `static/core/coords.js`（接入 M8 格表 + CPython 精确 IEEE-754 `pyRound`）、`scripts/sync_mobile_assets.py`（同步 M4/M5/M9 静态资源及 `booth_cells_C109.json`）与 `tests/fixtures/golden_vectors.json`。

## 2. 实测验证结果（均已同步至各模块 `testing.md`）
- `python3 scripts/verify_booth_cells.py` → **PASS (`errors=0`, 4,701 格)**
- `python3 scripts/agent_guard.py check-branch && check-privacy && check-spec ...` → **OK**
- `python3 -m unittest discover -s tests -v` → **74 / 74 PASS**（`11.033s`）
- `node --check` 覆盖全部前端 JS（`app.js`、`mobile.js`、`gps_nav.js`、`realtime_reroute_ui.js`、`core/*.js`）→ **OK**
- 严格 CSP 零内联 `onclick=` 与隐私门禁校验 → **OK**

## 3. Claude 审查意见区
（待 Claude Reviewer 在独立审核目录审查后填写。）
