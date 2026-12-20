---
phase: v1-0-0-docs
specs:
  - specs/v1.0.0-release-docs
branch: test/integration
reviewed_commit: 60e1e6f08bc6927f19a993415aa9e7a4547faa10
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: gemini
implementer: gemini
release_revision: ""
release_url: ""
updated_at: 2026-12-20T18:50:57+08:00
---

# 评审记录：v1.0.0 正式发布文档与图文用户手册（纯文档与 Mock 截图）

## 1. 变更摘要
- **重写 `README.md`**：精炼展示一句话定位、桌面主界面全景图、5 大特色功能速览表（链接直达图文手册）、本地 Python 与 Docker Compose 两种自部署方式、文档导航和常见问题；明确说明本项目为个人开源自部署工具，不含任何私人云端部署地址、服务名或 GCP 项目号。
- **新建 `docs/user-guide.md`**：按 5 大类别（看图与按日分区、查找添加与导入、动线编辑与策略重排、PDF/CSV/Obsidian 导出与同步、手机端与离线使用）配 8 张真实渲染截图说明。
- **新增 `docs/images/v1.0/`（8 张）**：全部使用独立临时 SQLite 数据库与纯 Mock 虚构数据实拍，均已逐张目视确认清晰度与零隐私泄露。
- **顺手修正 `docs/deployment.md`**：iOS 离线预热底图数量由旧版「3 张」更新为「4 张」。

## 2. 核验结果
- 本地链接校验：`README.md` 与 `docs/user-guide.md` 全部本地文档与图片相对路径有效。
- `scripts/agent_guard.py check-spec specs/v1.0.0-release-docs`、`check-privacy`、`check-review`：全部通过。
- 纯文档与截图改动，按 jing 既定规则由审核方直接提交 PR 待终审合入，合入后即可打 `v1.0.0` Tag 发布正式 Release。

### 主管终审 · 走 GitHub PR（2026-12-20 18:50 开单）
合入脚本把本单做成 PR（分支 `merge/phase-v1-0-0-docs`）。supervisor_signoff 随 PR 一起写入，jing 在 GitHub 上合并该 PR 即为终审签字；PR 未合并则本记录不会进 main。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
