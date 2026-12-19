---
phase: phase-fix-p0-session-restore
specs:
  - specs/fix-p0-session-restore
branch: test/integration
integration_branch: test/integration
scope: offline
scope_exempt: backend/server.py, static/app.js, static/index.html  # hub 文件：server 只加构建号模板与 /api/auth/me 的 session_expired；app.js 只在 boot 成功/失败处上报启动守护并带过期提示；index.html 只加 cmk-build meta 与 startup_guard.js
reviewed_commit: 35b76a1b39548f2d13b7ca39672520a50e8d1bb5
round: 1
status: APPROVED_TERMINATE
spec_partial: false
tests_synced: true
docs_exempt: ""
supervisor_signoff: APPROVED
reviewer: claude
implementer: claude
release_revision: ""
release_url: ""
updated_at: 2026-12-19T22:07:13+08:00
review_override: "jing 2026-12-19T22:07:13+08:00 (owner override, no Claude approval; status was READY_FOR_REVIEW)"
---

# 评审单：P0 部署后手机端空白主界面

jing 已在项目线程授权本 P0 由 Claude 全权修复并在测试通过、CI 绿后直接合入 main 并部署（owner override）。

## 根因
`sw.js` 自 M17 起字节未变（手工 `CACHE_VERSION`），之后的前端部署不会安装新 Service Worker；旧 SW 对 index.html/JS 走 Stale-While-Revalidate：
1. 部署后首次打开 = 旧前端 + 新 API，`/api/config` 已无 `entrances`，旧 `renderTopAndKpis` 抛 `Cannot convert undefined or null to object`。
2. 回填后缓存为旧 index.html + 新脚本（`route_editor_list.js` 缺失），页面在任何 API 调用前崩溃，持续空白。
线上日志显示当时手机 `/api/auth/me` 为已登录、`/api/booths` 正常，账号与会话均无问题。

## 改动
- 构建号（static/data 内容哈希）模板化进 `/sw.js` 与 `/index.html`；SW 缓存名含构建号，每次部署自动换新。
- SW 应用壳 Network-First（4s 回退缓存），install `cache: "reload"`，预缓存补齐 index 全部资源。
- `static/core/startup_guard.js`：启动失败自动修复一次（注销 SW + 删 `cmk-static-v*`，不碰 IndexedDB），否则显示恢复面板。
- `/api/auth/me` 增加 `session_expired`，前端过期时明确提示重新登录。

## 测试
见 `specs/fix-p0-session-restore/testing.md`：全量 `run-tests` OK；新增 `tests/test_p0_session_restore.py`（9 项）与 `tests/p0_startup_guard_node.js`（5 场景）；本机浏览器部署模拟三种场景通过。

#### 合入说明
修复部署后手机 PWA 空白：Service Worker 缓存随每次部署自动换新、页面网络优先，启动失败自动修复或显示恢复提示；会话真过期时明确提示重新登录。

### 主管 override 合入 · 2026-12-19 22:07（看板按钮）
jing 于 2026-12-19 22:07 (+0800) 在进度看板上点击「⚠ 跳过 Claude 审核，我已自审直接合入」。
本单**未经 Claude 审核通过**：override 时状态为 `READY_FOR_REVIEW`（第 1 轮），由 jing 本人审核后合入 `reviewed_commit` 35b76a1。上面的状态与终止标记由合并脚本按 jing 的 override 写入，隐私检查照常执行；其他检查的结果只作提醒，见合入输出。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
