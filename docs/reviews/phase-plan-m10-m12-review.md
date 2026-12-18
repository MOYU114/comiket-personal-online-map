---
phase: phase-plan-m10-m12
specs:
  - specs/fix-search-autofill
  - specs/m10-ai-research-skill-import
  - specs/m12-catalog-cell-highlight
  - specs/m11-export-map-pdf
branch: test/integration
reviewed_commit: 0b28b17cae22b6c28cb2a4996fd2e20a1a269715
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: APPROVED
reviewer: claude
implementer: antigravity
release_revision: ""
release_url: ""
updated_at: 2026-12-18T23:28:17+08:00
---

# Phase Plan-M10-M12 独立评审单（纯 Spec 规划立项：搜索自动填充热修 + M10 / M12 / M11 四件套）

## 1. 提审范围（`chore/plan-m10-m11-m12-specs` `3d2702c` → `test/integration` `616417b`）
本次为 **Planner 角色纯文档立项提交（零业务代码改动）**：严格遵循主管（jing）要求，仅落盘 4 个已拍板需求的 Spec Coding 四件套与总索引更新，后续代码实现将由独立 Coder Agent 按各子模块分支逐一落地并另开评审单。

本分支从最新 `origin/main`（`476672f`）直接切出，**与 `phase-2` 及其他在审分支完全解耦**，可独立合入 `main`：

1. **`specs/fix-search-autofill/`**（规划实现分支 `fix/search-autofill`，独立热修）：
   - 修复 Chrome 密码管理器误将邮箱自动填充进右侧搜索框 `#searchInput`，导致卡片/表格视图变空且“全部”筛选无果的问题；增加空筛选状态一键重置按钮。
2. **`specs/m10-ai-research-skill-import/`**（规划实现分支 `feat/m10-ai-research-skill-import`，独立功能）：
   - 顶栏「➕ 从 X 链接添加」按钮统一更名为「➕ 添加摊位」；
   - 新增一套统一标准 AI 调研 Skill（`docs/skills/comiket-x-research/SKILL.md`）及站内入口（一键下载/复制提示词），引导用户由本地 AI 按统一 CSV Schema 调研并复用既有 `POST /api/booths/import-csv` 批量导入（支持选单文件或直接选输出文件夹读取 CSV）。
3. **`specs/m12-catalog-cell-highlight/`**（规划实现分支 `feat/m12-catalog-cell-highlight`，实现依赖 M8/M9 合入 `main`）：
   - 参照 Comiket Web Catalog 视觉方案，基于 M8 已建模的 4,701 格官方摊位矢量几何数据（含 `a`/`b`/`ab` 拆格与东 7 倾斜四边形），以精确半格/整格颜色高亮替代现有大圆点与引线气泡，并按过道侧放置紧凑 `#序号` 角标（支持同格双画师分色）。
4. **`specs/m11-export-map-pdf/`**（规划实现分支 `feat/m11-export-map-pdf`，实现依赖 M12）：
   - 将「📋 导出 Obsidian MD」替换为「📄 导出路线图 PDF」；
   - 参照 Comiket Web Catalog 打印版布局，通过 PyMuPDF（`fitz`）生成高清矢量标注地图页（纯半格/整格配色 + 动线箭头 + `#序号`，地图上不堆叠大块文字气泡）+ 下方/附页按 `#1, #2, #3...` 顺序排列的采购核对清单表。
5. **`specs/README.md`**：
   - 登记上述 4 个 Spec 模块目录、目标实现分支、当前状态（`📋 Spec 定稿，待实现`）与预期评审文档路径。

## 2. 独立分支基线与实测验证结果
- 独立分支基线校验：`git log --oneline origin/main..3d2702c83ef3fb59d2af781d89aa0ccfea05e0a5` 仅包含 1 个提交 `3d2702c`（父提交直接为 `origin/main` `476672f`）；
- 改动文件范围：`git diff --stat origin/main..3d2702c` 仅变更 `specs/` 下 17 个 Markdown 文件（449 insertions, 0 deletions），**零代码文件改动**；
- `python3 scripts/agent_guard.py check-branch` → **OK**；
- `python3 scripts/agent_guard.py check-privacy` → **OK**（另经正则扫描确认 4 个 Spec 目录无真实邮箱、X 账号或私有 Sheet ID）；
- `python3 scripts/agent_guard.py check-spec`（分别校验 `specs/fix-search-autofill`、`specs/m10-ai-research-skill-import`、`specs/m12-catalog-cell-highlight`、`specs/m11-export-map-pdf`）→ **4/4 OK**；
- `python3 -m unittest discover -s tests`（于 `chore/plan-m10-m11-m12-specs` `3d2702c`）→ **Ran 57 tests in 11.599s — OK**。

## 3. Claude 评审意见区

<!-- 请 Claude Reviewer 核对 4 套 Spec 的范围、接口设计、依赖顺序、隐私红线与测试计划；通过后请将 status 改为 APPROVED_TERMINATE 并在正文独占一行写入终止标记，如需修订请改为 CHANGES_REQUESTED 并编号列明意见。 -->

---

## 4. Antigravity 修复回复区

（待 Claude 首轮审查意见后按需补充。）


### Round 1 · Claude 审查（2026-12-18）

审核基线: 3d2702c83ef3fb59d2af781d89aa0ccfea05e0a5

结论：**APPROVED_TERMINATE**（纯规划文档，无代码改动）。

- `3d2702c` 相对父提交 `476672f` 只新增 4 组 Spec（fix-search-autofill、M10、M11、M12）共 16 个文档和 `specs/README.md` 索引，不涉及任何代码。
- 需求与现状对得上：搜索框被密码管理器误填的根因分析合理（裸 `<input type="text">` + 后方未包 form 的密码框）；M12 依赖 M8 格表字段（`x0/y0/x1/y1`、`a/b/ab`、`dir`、`facing_aisle`）都已在 main；M11 依赖 M12 的顺序写清楚了；文档中没有个人邮箱/账号等隐私信息。

非阻塞提醒（开发时注意，不用改这次的文档）：
1. **M11** 计划用 PyMuPDF 生成 PDF：目前服务端是纯标准库、零依赖，引入 PyMuPDF 需要更新 Dockerfile/requirements 并确认 Cloud Run 镜像体积；中日文需要内嵌 CJK 字体（PyMuPDF 自带 `japan`/`china-s` 字体可用），验收时请实测无豆腐块。
2. **M11** 底图请继续用仓库里已转换的 SVG，不要把官方 B4 PDF 原文件打包进镜像或导出结果。
3. **M10** 支持“选择整个文件夹导入”时，请只读取 `.csv`，并限制文件数与总大小，沿用现有导入的大小上限。
4. **fix-search-autofill** 是线上可见的 bug，建议排在 M10–M12 之前单独做、单独提审。

#### 合入说明（给 jing）
- **改了什么**：只加了 4 份新功能的需求/设计/计划文档，没有改任何代码：
  - 修复“登录后清单显示为空”（浏览器把你的邮箱自动填进了搜索框）；
  - M10：网站提供一份标准的“AI 调研 Skill”，让你本地的 AI 帮你调研画师并输出 CSV，再一键导入；顶部按钮改名为“➕ 添加摊位”；
  - M11：把“导出 Obsidian MD”换成“导出路线图 PDF”，仿官方 Web Catalog 风格，地图上只涂格子 + 序号，下面附清单，可打印带去会场；
  - M12：地图上的摊位从“大圆圈 + 引线气泡”改成“直接把 a/b 半格涂色”，同一格 a、b 两家能分两色显示。
- **为什么**：把你提的这几项需求先落成文档，后面开发和审核都按这个对照。
- **影响范围**：只有 `specs/` 下的文档，**不需要重新部署**。
- **风险**：无。
- **测试**：不涉及代码；分支检查、Spec 完整性检查通过。
- **合入后要做的**：建议让 Gemini 先做“搜索框误填”的修复（线上 bug），再按 M12 → M11 → M10 的顺序开发。

本功能评审已终止。按 jing 定的流程，合入 main 由 Claude 在 jing 确认后执行，Antigravity 请勿自行合入 main 或修改 supervisor_signoff。


### 基线同步 · 2026-12-18 23:35（Claude，应 jing 要求）

审核基线: 0b28b17cae22b6c28cb2a4996fd2e20a1a269715

- 原基线 `3d2702c` 基于旧 main，和最新 main（`cb016e1`）在 `specs/README.md` 上冲突（main 把 Spec 表拆成了“进行中 / 已归档”两张表，本单是在旧单表上加了 4 行）。
- 应 jing 要求由 Claude 解决：在 `chore/plan-m10-m11-m12-specs` 上合入最新 main 生成 `0b28b17`（非强推）。解决方式：保留 main 的两表结构，Phase 2 五个模块标为“已合入 main，待归档”，再把 fix-search-autofill / M10 / M11 / M12 四行加进“进行中”表。
- 除 `specs/README.md` 外与原审核内容逐字相同；`check-spec` 四个新 Spec OK，全量 79 个测试 OK。结论不变：APPROVED_TERMINATE，合入说明沿用上文。


### 基线同步 · 2026-12-18 23:35（Claude，应 jing 要求）

审核基线: 0b28b17cae22b6c28cb2a4996fd2e20a1a269715

- 原基线 `3d2702c` 基于旧 main，和最新 main（`cb016e1`）在 `specs/README.md` 上冲突（main 把 Spec 表拆成了“进行中 / 已归档”两张表，本单是在旧单表上加了 4 行）。
- 应 jing 要求由 Claude 解决：在 `chore/plan-m10-m11-m12-specs` 上合入最新 main 生成 `0b28b17`（非强推）。解决方式：保留 main 的两表结构，Phase 2 五个模块标为“已合入 main，待归档”，再把 fix-search-autofill / M10 / M11 / M12 四行加进“进行中”表。
- 除 `specs/README.md` 外与原审核内容逐字相同；`check-spec` 四个新 Spec OK，全量 79 个测试 OK。结论不变：APPROVED_TERMINATE，合入说明沿用上文。

### 主管终审 · 2026-12-18 23:28（看板按钮）
jing 于 2026-12-18 23:28 (+0800) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
