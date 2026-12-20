# AGENTS.md — Comiket Planner 研发共识与多 Agent 协作约束

> **强制生效声明**：所有参与本仓库的 AI Agent（Antigravity / Swarm Workers / Claude Reviewer / Release Agent）与自动化脚本在读写代码、建分支、提审、合并、发布前，**必须完整遵守本文件全部约束**。门禁脚本 `scripts/agent_guard.py` 对核心规则执行程序级强制校验。
>
> **产品宪章**：[docs/constitution.md](docs/constitution.md) 记录产品原则和已定决策。需求单和设计不得违背宪章；有冲突时先问 jing，由 jing 决定后改宪章，不得自行绕过。

---

## 1. 端到端研发落地总流程（Reusable Spec-Coding Workflow）

```mermaid
flowchart TD
    Req["1. 需求梳理与模块拆分\n用户提出需求 → 拆解为独立 Feature"] --> Branch["2. 从最新 main 建立 feat/<feature>\n在该分支的 specs/<feature>/ 先写 Spec 四件套"]
    Branch --> Dev["3. 在同一特性分支实现与自测\n同步更新 Spec 和测试记录"]
    Dev --> SyncTest["4. 合并至测试分支 & 测试同步\n合入 test/integration\n运行全量测试并同步更新 specs/<feature>/testing.md"]
    SyncTest --> SubmitReview["5. 同次推送提审给 Claude 独立审核\n写入对应 docs/reviews/phase-*-review.md\nstatus: READY_FOR_REVIEW + reviewed_commit + tests_synced: true\n与合入改动同一次推送至 origin/test/integration\n（审核期间合新功能须另开新单，禁改旧单 reviewed_commit）"]
    SubmitReview --> ClaudeReview{"6. Claude 监听并审查\n对照代码 + Spec + testing.md"}
    ClaudeReview -->|"发现问题: status=CHANGES_REQUESTED"| AutoFix["7. Antigravity 监听并自主修复\n逐条修复 + 补测 + 更新 testing.md\n写入修复回复 + status=FIXED_READY_FOR_REVERIFY\n推送至 origin/test/integration"]
    AutoFix -->|"上限 5 轮防死循环"| ClaudeReview
    ClaudeReview -->|"全部通过: status=APPROVED_TERMINATE\n+ 独占一行终止标记"| GuardCheck["8. agent_guard.py 门禁校验\n--no-renames 仅比较代码变更(排除 docs/reviews/)\ngit show 读取 target_ref 评审单 + Spec + 隐私 + 单测"]
    GuardCheck --> Supervisor{"9. 主管(jing)在看板终审核对\n呈报 Spec + testing.md + Claude 评审记录"}
    Supervisor -->|"有补充意见"| AutoFix
    Supervisor -->|"jing 在看板点「同意合入 main」"| MergeMain["10. 看板触发合入脚本将评审单审过的 reviewed_commit 合入 main\n(通过 agent_guard.py check-merge / CI main-merge-gate)\nAG 任何情况下不推 main 也不改 supervisor_signoff"]
    MergeMain --> NotifyUser["11. 合入完成后通知主管与 Antigravity\nAntigravity git fetch origin 同步 main 后继续下一阶段 / 按需触发发布 Agent"]
```

---

## 2. Git 分支治理硬约束（绝对红线）

1. **禁止直接操作 `main` / `master`（`main` 唯一合入通道）**：
   - Antigravity（AG）在**任何情况下都严禁推送 `main`（或 `master`）、严禁在主分支提交或强推（`git push --force`）、严禁修改 `supervisor_signoff`**。
   - **`main` 只由主管（jing）在看板上点击「同意合入 main」后，由合入脚本精确合入该评审单已审核通过的 `reviewed_commit`**（正常路径：Claude `APPROVED_TERMINATE` + 测试通过）。**jing 是仓库 owner，优先级高于所有 Agent**：jing 本人用 git 手动合并，或在看板点「⚠ 强制合入（jing）」，都直接有效（见 4.7）。
2. **一需求一分支**：
   - 必须从最新 `main` 拉出独立分支：
     - 功能分支：`feat/<module-id>-<short-name>`（例：`feat/m1-mobile-ui`、`feat/m2-vector-map`）
     - 缺陷修复：`fix/<short-name>`
     - 工程治理：`chore/<short-name>`（例：`chore/m0-agent-governance`）
3. **集成测试分支（`test/integration`）与同次推送带评审单硬约束**：
   - 所有特性/修复分支开发完成且本地自测通过后，合入 `test/integration` 做跨模块集成预览与回归，冲突由各自分支在合入时解决。**`test/integration` 只是集成预览，不是进 `main` 的门槛**（jing 2026-12-19 定）：进 `main` 是按功能合入，即看板把评审单的 `reviewed_commit`（特性分支上的提交）合入最新 `main`；`reviewed_commit` 不要求已经在 `test/integration` 上，看板只做提示。不要把 `test/integration` 整体合进 `main`，那样会把没审完的单子一起带上线。
   - **合入必带评审单（同一次推送）**：往 `test/integration` 合入任何功能或修复，**必须在同一次 `git push` 中带上对应的 `docs/reviews/phase-*-review.md`**（`status: READY_FOR_REVIEW`，写明 `reviewed_commit`）；没有对应评审单的改动会被当作未审核，阻止其后的合入。
   - **一单对一基线（`reviewed_commit` 填功能/修复分支提交，禁改待审单）**：一张评审单只对应它的 `reviewed_commit`；**评审单的 `reviewed_commit` 必须填写该功能/修复分支（从最新 `main` 切出）的最新提交，严禁填写 `test/integration` 上的合并提交**；若功能依赖另一个未合入 `main` 的功能，应基于该依赖分支切出并在评审单中写明依赖，确保每张单子都能独立合入 `main`、互不阻塞。审核期间如果再往 `test/integration` 合入新功能或无关改动，**必须另开新的评审单，严禁修改已提审评审单的 `reviewed_commit`**（仅对同一评审单 `CHANGES_REQUESTED` 的定向修复才在原单更新为 `FIXED_READY_FOR_REVERIFY`）。
4. **Swarm 并行隔离原则**：
   - 启动 Swarm 并行开发多个模块时，每个写代码 Worker 必须使用隔离工作区（`workspace: "share"`）并锁定各自的特性分支；
   - 由 Coordinator 统一负责将各特性分支合入 `test/integration`、解决冲突、跑全量回归并更新测试与评审文档。
5. **Worktree 统一存放与合入后自动清理**：
   - 任何 Agent（Antigravity / OpenAI / Claude 等）在本机为本仓库新建 git worktree 时，**只能建在 `~/comiket-worktrees/<分支名把 / 换成 ->` 下**（例：`git worktree add ~/comiket-worktrees/feat-m14-circle-csv-import -b feat/m14-circle-csv-import origin/main`）；严禁建在 `~/Documents` 或仓库目录内；Agent 自带的隔离工作区（如 Antigravity swarm worktrees）不受此限。
   - 不要在主工作目录里切分支开发；用完的 worktree 保持「已提交、已推送、无未提交改动」。
   - 主管在看板点「同意合入 main」后，本机清理脚本会自动删除 `~/comiket-worktrees/` 下**分支已进 `main` 且没有未提交改动**的 worktree 及其本地分支；`review`、`integ-merge` 两个共享工具 worktree 与 detached HEAD 不会被删。未合入或有改动的 worktree 会保留，由创建者自行处理。

---

## 3. Spec Coding 按功能分目录留痕规范

每个功能/模块必须在 `specs/<feature>/` 下独立建文件夹，**先有 Spec 设计，再写代码，全程留痕**：

```text
comiket-planner/
├── AGENTS.md                        # 本文件：全局协作与研发约束
├── scripts/agent_guard.py           # 自动化门禁校验脚本
├── docs/
│   ├── constitution.md              # 产品宪章：产品原则与已定决策（简短）
│   ├── architecture/                # 架构总览 README.md + 按领域分篇的设计说明
│   └── reviews/                     # Claude ↔ Antigravity 同步评审文档（phase-N-review.md）
└── specs/
    ├── README.md                    # 全局 Spec 索引与多阶段进度总表
    ├── <feature>/                   # 进行中 / 待合入 main 的功能 Spec
    │   ├── requirements.md          # 需求文档（目标、范围、非目标、验收标准）
    │   ├── design.md                # 详细设计文档（架构、接口、数据结构、边界与风险）
    │   ├── design/                  # 本功能设计稿/线框图/前后对比截图（按需存放）
    │   ├── roadmap.md               # Task Roadmap（细分任务勾选与执行留痕）
    │   └── testing.md               # 测试文档（测试计划、执行命令、与 Claude 同步的实测记录）
    └── archive/                     # 已合入 main 的历史 Spec 归档目录
        └── <merged-feature>/        # 例：m0-governance, m1-mobile-ui, m2-vector-map, m6-google-auth-cloud-sync
```

- **强制要求**：
  - **需求单须符合宪章。** 写 `requirements.md` 前先读 [docs/constitution.md](docs/constitution.md)；需求与宪章冲突时先问 jing，不得在需求单里另立相反的规则。
  - **架构说明写进分篇。** 新增或改动模块时，在 `docs/architecture/` 对应分篇补一段（文件、数据流、双端做法）；不要再写 `docs/design/architecture.md`（已改为迁移说明）。
  - **计划书随实现提审和合入。** 新功能直接在对应的 `feat/*` 分支维护 `specs/<feature>/` 四件套和总索引。写代码前完成 `requirements.md`、`design.md`、`roadmap.md`，并在 `testing.md` 记录测试计划。
  - 仅做规划时，提交并推送到该特性分支即可。不开独立计划分支，不为计划书单独建评审单、合入 `test/integration` 或合入 `main`。实现和自测完成后，规格、实现和测试一起集成、提审和合入。分期交付时，每期规格随对应实现提审。
  - 每次向 `test/integration` 提审或修复后，必须同步更新对应模块的 `testing.md`（写明最新 commit、测试命令、通过项数与新增回归用例）；
  - **自动归档机制（看板合入触发）**：主管（jing）在看板点击「同意合入 main」时，合入脚本会**自动将评审单 frontmatter `specs:` 中列出的功能目录迁入 `specs/archive/<feature>/`** 并同步更新 `specs/README.md`，保持 `specs/` 根目录整洁。`scripts/agent_guard.py check-spec` 自动兼容 `specs/<feature>` 与 `specs/archive/<feature>`，确保历史评审单与 CI 校验持续通过。
    - **例外 1（历史纯需求/设计单）**：仅新增或修改 Spec 文档、未合入实现代码的纯需求评审单**不会**自动归档；
    - **例外 2（分期未完功能）**：若某功能跨多个 Phase/评审单分期落地、本次合入时尚未完结，必须在评审单 frontmatter 中显式填写 `spec_partial: true`，告知合入脚本暂不归档该目录。

---

## 4. Antigravity ↔ Claude 跨 Agent 自动审查闭环协议

### 4.1 评审文件位置与元数据格式
- 每个阶段在 `test/integration` 分支维护独立评审文件：`docs/reviews/phase-<N>-review.md`。
- 文件顶部必须使用标准 YAML Frontmatter：

```yaml
---
phase: phase-1
specs:
  - specs/m1-mobile-ui
  - specs/m2-vector-map
branch: test/integration
reviewed_commit: <从最新 main 切出的功能/修复分支最新提交 SHA（严禁填 test/integration 合并提交）>
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
spec_partial: false # 可选：分期未完功能填 true，阻止合入脚本自动归档 specs: 中的目录
docs_exempt: ""     # 可选：确实无需更新架构/接口/部署文档时填写理由，由 Claude 审核
screenshots_exempt: "" # 可选：纯后端/流程改动、界面没有变化时填写理由（截图为建议项，见 4.6 第 5 条）
release_revision: ""
release_url: ""
updated_at: 2026-12-18T20:20:00+08:00
---
```

### 4.2 状态枚举与流转规则
| `status` 值 | 写入方 | 含义与下一步动作 |
| :--- | :--- | :--- |
| `READY_FOR_REVIEW` | Antigravity | 代码、Spec、`testing.md` 已同步并推至 `test/integration`，等待 Claude 首轮审查 |
| `CHANGES_REQUESTED` | Claude | 存在需修改意见（编号 `R1`, `R2`...），触发 Antigravity 监听后自主修复 |
| `FIXED_READY_FOR_REVERIFY` | Antigravity | 已逐条修复、补测、更新 `testing.md` 与修复回复区，推至 `test/integration` 等 Claude 复审 |
| `APPROVED_TERMINATE` | **仅限 Claude** | 审查全部通过；必须同时在正文**独占一行**写入终止指令（格式：`<!-- TERMINATE_REVIEW_LOOP: APPROVED -->`，说明注释中禁止内嵌完整标记以免误匹配） |

> **审核方不限模型（jing 2026-12-20 定）**：本文件里写的“Claude”都指当前审核方（评审单 `reviewer:` 填的模型），Claude 额度用完时可换 Codex、Gemini、Astra 等，门禁只认状态不认模型。换法见 `docs/reviews/README.md`「切换审核模型」。

> **合入 main 走 GitHub PR（jing 2026-12-20 定）**：审核通过后，由看板合入脚本把审过版本做成 PR（分支 `merge/<phase>`）开到 `main`，jing 在 GitHub 上看完点合并即为终审签字；下文“在看板点「同意合入 main」”都按此理解。做法见 `docs/reviews/README.md`「合入走 GitHub PR」。

> **角色写权限硬隔离与评审单绑定红线（jing 拍板）**：
> - **Antigravity（implementer / AG）职责边界**：仅负责特性/修复分支开发 → 合入 `test/integration` → 测试全绿并更新 `testing.md` → **在同一次推送里带上对应的 `docs/reviews/phase-*-review.md`（`status: READY_FOR_REVIEW`，写明 `reviewed_commit`）** → 若收到 `CHANGES_REQUESTED` 则按意见修复并标 `FIXED_READY_FOR_REVERIFY`。**AG 任何情况下都不推 `main`、不改 `supervisor_signoff`、不写 `APPROVED_TERMINATE`**。
> - **一单对一基线**：一张评审单只对应它的 `reviewed_commit`（**必须填该功能/修复分支的最新提交，不填 `test/integration` 合并提交**；若有前置未合入依赖则基于依赖分支切出并在评审单写明依赖，确保各单独立合入 `main` 互不阻塞）；审核期间如果再往 `test/integration` 合入新功能，必须**另开新的评审单**，**严禁修改已提审评审单的 `reviewed_commit`**。没有对应评审单的 `test/integration` 改动会被视作未审核，阻止后续合入。
> - **Claude（reviewer）职责边界**：负责独立审查、写入 `CHANGES_REQUESTED` 或 `APPROVED_TERMINATE` + 独占一行终止标记，将结果呈报至看板待主管（jing）终审。
> - **`main` 唯一合入方式**：`main` **只由主管（jing）在看板上点击「同意合入 main」后，由合入脚本精确合入该评审单审过的 `reviewed_commit`**（通过 `agent_guard.py check-merge` / CI `main-merge-gate`）。

### 4.3 `reviewed_commit` 代码一致性校验规则（关键门禁语义）
> **为什么必须排除 `docs/reviews/`**：Claude 提交评审意见与 `APPROVED_TERMINATE` 到 `docs/reviews/phase-N-review.md` 时，Git `HEAD` 会前进一步。若直接比较 `reviewed_commit == HEAD` 会导致永远校验失败。

- **严格门禁语义**（由 `scripts/agent_guard.py check-review` 与 CI `main-merge-gate` 共同强制执行）：
  1. 拒绝工作区存在未提交改动的评审单，并严格通过 `git show <target_ref>:<review_file>` 读取已提交版本（防止未提交的本地篡改绕过）；
  2. 校验正文存在**独占一行**的终止标记（`^<!-- TERMINATE_REVIEW_LOOP: APPROVED -->\s*$`）；
  3. `reviewed_commit` 必须是 `<target_ref>` 的祖先提交（`git merge-base --is-ancestor`）；
  4. 执行 `git diff --no-renames --name-only <reviewed_commit>..<target_ref>`（显式关闭重命名检测，防止 `git mv code.py docs/reviews/` 绕过），过滤掉 `docs/reviews/` 前缀后，**剩余非评审文件列表必须为空**；
  5. **看板合入文档完整性门禁**：合入 `main` 前，看板合入脚本会校验代码改动与核心文档的同步性，出现以下任一遗漏将**拒绝合入**：
     - 新增 `backend/*.py`、`static/core/*.js` 或 `scripts/*.py` 文件，但未在 `docs/architecture/` 下任一文件中写明；
     - 新增 `/api/...` 接口路径，但未更新 `docs/api.md`；
     - 修改依赖配置（`requirements*.txt`、`Dockerfile`、`package.json`），但未更新 `docs/deployment.md`。
     - 若本次改动确实无需更新上述文档，须在评审单 frontmatter 中填写 `docs_exempt: <理由>`，由 Claude 在评审阶段审核确认；
  6. 推荐在 GitHub 仓库开启 `main` 分支保护（必须走 PR、必须通过 `verify` 与 `main-merge-gate` CI 校验、禁止强推）。

### 4.4 同步方式、监听、防死循环与主管终审
1. **GitHub 远端同步约定（独立 Worktree + 同次推送带评审单）**：
   - Claude 在独立的审核 worktree 中**仅修改 `docs/reviews/`**，提交后推送至 `origin/test/integration`，不在实现方目录直接读写；
   - Antigravity 往 `test/integration` 合入任何功能或修复时，**必须在同一次 `git push origin test/integration` 中一并带上对应的 `docs/reviews/phase-*-review.md`（`status: READY_FOR_REVIEW` + `reviewed_commit`）**；禁止推送不带评审单的“裸改动”（否则被当作未审核，阻止后续合入）；
   - 一张评审单只对应它的 `reviewed_commit`；**评审单的 `reviewed_commit` 填该功能/修复分支（从最新 `main` 切出）的最新提交，不要填 `test/integration` 上的合并提交**（若依赖另一未合入功能则基于该分支切出并在评审单注明依赖），使每张单子可独立合入 `main`、互不阻塞；审核期间若再向 `test/integration` 合入新功能，必须另开新评审单，不得修改已提审单子的 `reviewed_commit`；
   - Antigravity 每次读取或更新评审文档前，必须先执行 `git pull --rebase origin test/integration`，杜绝合并冲突。
2. **监听方式**：使用 Antigravity 内置定时调度（`schedule`）定期 `git fetch origin` 检查 `origin/test/integration` 上 `docs/reviews/phase-<N>-review.md` 的状态变更，禁止空转 `sleep` 轮询。
3. **轮次上限**：单 Phase 最多自动往返 **5 轮**；超限或存在架构分歧时立即暂停并上报主管（jing）仲裁。
4. **主管看板终审、脚本合入 `main` 与后续同步**：
   - **谁合入 `main`**：经主管（jing）确定，**AG 任何情况下都不推 `main`、不改 `supervisor_signoff`；`main` 只由 jing 在看板上点「同意合入 main」后，由合入脚本合入评审单里审过的 `reviewed_commit`**。
   - **闭环步骤**：
     1. Antigravity 完成分支开发 → 合入 `test/integration` → 跑全量单测并更新 `specs/<feature>/testing.md` → **在同一次推送里带上对应 `docs/reviews/phase-*-review.md`（`status: READY_FOR_REVIEW` + `reviewed_commit`）**；审核期间若另合新功能，则开新评审单不改旧单；
     2. Claude 审核全部通过后签发 `APPROVED_TERMINATE` + 独占一行终止标记，看板展示待主管（jing）终审；
     3. jing 在看板点击「同意合入 main」后，**由合入脚本记录签发并将该评审单已审过的 `reviewed_commit` 合入 `main`**（通过 `agent_guard.py check-merge` / CI `main-merge-gate`）；
     4. 合入完成后，Antigravity 执行 `git fetch origin` 将 `main` 最新提交同步到工作分支（及 `test/integration`），再继续下一阶段开发（或按需触发发布流程）。

### 4.5 多 coder 分工、提审节奏与窗口管理（jing 2026-12-19 定）
1. **按范围分工，一个 coder 只负责一个范围（scope）**。范围以看板目录下的 `scopes.json`（`~/comiket-dashboard/scopes.json`）为准，看板合入脚本按它做范围门禁：
   | scope | 负责内容 | 主要文件 |
   | --- | --- | --- |
   | `venue` 场馆与寻路 | 入口/出口/馆间连接、路网、通行规则、寻路、导出、GPS | `data/event_config.json`、`data/nav_graph_*`、`backend/router.py`、`backend/hall_*.py`、`backend/*exporter.py`、`static/core/router.js`、`static/core/hall_*.js`、`static/core/map_viewport.js` |
   | `editor` 动线编辑器 | 编辑弹窗、拖动吸附、摊位格与动线叠加、一键生成、探索 | `backend/route_plan.py`、`backend/route_groups.py`、`static/core/route_*.js`、`static/core/manual_route_editor.js` |
   | `offline` 离线与平台 | PWA、Service Worker、IndexedDB、安卓/iOS 打包 | `static/sw.js`、`static/manifest.json`、`static/core/data_provider.js`、`static/core/idb_*.js`、`mobile/` |
   | `import` 录入与识别 | 粘贴识别、展位选择器、CSV 导入、OCR、AI Skill | `backend/booth_*.py`、`backend/x_*.py`、`static/core/booth_*.js`、`static/core/x_parser.js` |
   | `governance` 流程与看板 | 门禁脚本、CI、评审模板与流程规范 | `scripts/agent_guard.py`、`.github/**`（`AGENTS.md` 属共享文件） |
   - 评审单 frontmatter 必须写 `scope:`；改到其他范围的文件应写进 `scope_exempt:` 并说明理由。越界只作提醒（`check-submit` 和看板合入都列出来），不拦提审也不拦合入。
   - 公共文件（`static/app.js`、`static/index.html`、`static/styles.css`、`static/mobile.*`、`backend/server.py`、`backend/db.py`、`backend/config.py`）每个文件单次改动不超过 **120 行**，只做接线，逻辑放进本范围的模块。
   - 各范围的样式写进自己的 css 文件（如 `static/route_editor.css`、`static/hall_entrances.css`、`static/offline.css`），不要堆进 `styles.css`。
   - `specs/`、`docs/`、`tests/` 为共享目录，任何范围都可以改。
2. **整个需求全部做完再提审一次，不按分期提审**。只有卡在外部条件上（例如 TestFlight 账号、真机）才分期，并在评审单写 `spec_partial: true` 说明缺什么。
3. **计划书、需求单不单独审、不单独合入**。规格写在 `specs/<feature>/`，放在 feat 分支里，和实现一起提审、一起合入。
4. **`reviewed_commit` 必须填特性分支上的提交**，不能填 `test/integration` 上的合并提交，否则会把同期其他单子一起带进 `main`（见 4.4）。
5. **哪边后合入 `main`，哪边负责 rebase**；不要为了等别的单子合入而推迟提审。
6. **worktree 统一放在 `~/comiket-worktrees/`**，每个需求一个独立分支和 worktree；不要在 jing 的主工作目录或其他 coder 的 worktree 里改代码。
7. **需求合入后，对应的 coder 窗口可以关闭**；还有后续任务的窗口保留。
8. **场馆数据以官方场馆图为准**（Big Sight 官方总图 + 当届会场图），对照核实后直接标 `verified`，不要因为“未核实”过度防御、让功能不可用；场馆结构一般不会大变。
9. **审核按 spec 分会话**：一个 spec（需求单）对应一个独立的审核会话，同一个 spec 的复审回到原来的会话继续；不要把所有审核压在同一个会话里。


### 4.6 提审自检、测试分工与 CI（jing 2026-12-19 定）
1. **提审前必须跑 `check-submit`**。开发方把评审单写成 `READY_FOR_REVIEW`（或 `FIXED_READY_FOR_REVERIFY`）并推到 `test/integration` 之前，在自己的特性分支 worktree 里运行：
   ```bash
   python3 scripts/agent_guard.py run-tests          # 装 / 不装 PyMuPDF 两种环境跑全量 + node 测试，通过后按提交记账
   python3 scripts/agent_guard.py check-submit docs/reviews/phase-<id>-review.md
   ```
   `check-submit` 不通过就不要提审。它检查：
   - 当前在 `feat/`、`fix/`、`chore/` 分支上，工作区干净，分支已推送且本地与 `origin/<分支>` 一致；
   - 评审单存在，frontmatter 有 `phase`、`scope`、`status`、`reviewed_commit`、`specs`、`tests_synced: true`，`specs` 四件套齐全；
   - `reviewed_commit` 在本特性分支上，并且就是分支最新的代码提交（之后只允许改 `docs/reviews/`）；不是 `test/integration` 上的合并提交，历史里也没有带进 `test/integration` 的合并提交；
   - `reviewed_commit` 基于最新 `origin/main`（落后就先 `git rebase origin/main`，重跑测试，再推送并更新 `reviewed_commit`）；
   - 范围门禁通过（与看板合入脚本同一套 `scopes.json` 规则）；
   - 两种测试环境都有通过记录（`run-tests` 记录），或者 GitHub CI 对该提交已经是绿的；
   - 手机端和桌面端功能截图（见第 5 条）：缺了只提醒，不拦提审。
2. **测试由开发方和 CI 负责，审核方不跑全量**。
   - 开发方：本地跑 `run-tests`，并在 `testing.md` 写明提交号和结果。
   - GitHub CI：`feat/**`、`fix/**`、`chore/**` 一推送，就在 `with-pymupdf`、`without-pymupdf` 两套环境跑全量 unittest、JS 语法检查和独立 node 测试。
   - 审核方（Claude）：以 CI 结果为准，只读代码、对照 Spec、做实机抽查；不在本地重复跑全量。CI 没绿的单子直接退回，不进入代码审查。
3. **计时类断言只在 CI 上强校验**（环境变量 `CI` 或 `COMIKET_PERF_STRICT`）；本机负载高时只验证功能结果，不验证耗时。
4. **整单做完再提审**（见 4.5 第 2 条），基于最新 `main`；提审时只需在对话里说一句“某某提审了”，审核方自己读评审单。
5. **建议附手机端和桌面端功能截图**（jing 2026-12-19 定；当晚改为建议项，不强制）。有界面改动的单子，最好在评审单正文写一节「#### 功能截图」，贴出改动功能在**手机端（375px 宽）**和**桌面端（1440px 宽）**的截图，每张写一句说明（截的是什么、在哪一步）。`check-submit` 缺截图只提醒，不拦提审；界面没变化的单子可写 `screenshots_exempt: <理由>` 关掉提醒。
   - **一键截图**（已自动登录，不会停在登录页）：
     ```bash
     python3 scripts/agent_guard.py screenshot --phase phase-<id> --page home=/
     # 截图前要先点开某个按钮或弹窗：--click home="<CSS 选择器>"（可重复，按顺序点）
     # 只想手动看看：python3 scripts/agent_guard.py screenshot --serve（打印本地地址、示例账号和临时密码）
     ```
     它用当前 worktree 的代码在 `127.0.0.1` 起一个服务，数据库是新建的临时文件，并清掉云端备份、Google 登录等生产环境变量；在里面注册一次性示例账号 `demo@screenshot.test`（密码每次随机生成，不落盘、不进仓库），预置几条摊位和一条第 1 天动线；再用本机 Chrome 无头按 375×812（手机）和 1440×900（桌面）截整页，存到 `docs/reviews/screenshots/<phase>/mobile-375-<名字>.png` 和 `desktop-1440-<名字>.png`，最后打印可以直接贴进评审单的 markdown。结束后临时服务和数据库都会删掉，所以这个账号**不存在于生产环境**，也不会碰到线上数据。
   - 需要 Node.js 和 npm 包 `playwright-core`（不进仓库）。缺的话脚本会提示，装一次即可：`npm install --prefix ~/.cache/comiket-playwright playwright-core`。
   - 截图放在 `docs/reviews/screenshots/<phase>/`，随评审单一起推送；这个目录在 `docs/reviews/` 下，不影响 `reviewed_commit` 一致性校验。

---

## 5. 安全与隐私红线

- 严禁提交或打包进镜像的任何文件：`.env`、`data/booths.csv`、`data/*.db*`、`*.sa.json`、`credentials*.json`。
- 严禁在公开代码、配置、测试、Spec 或评审文档中写入真实个人邮箱、X 账号、私人 Google Sheet ID 或 GCP 密钥。
- 严禁在任何文件（含评审单 `release_url`、Spec、测试）中写入线上部署地址（`*.run.app`）、Cloud Run 服务名或 GCP 项目编号；评审单 `release_url` 留空，版本号用 `<service>-000NN-xxx` 形式，`check-privacy` 会扫描文件内容拦截。
- 所有前端动态文本插值必须经过 `escapeHtml()`，所有外链必须经过 `http:/https:` 协议白名单校验，禁止新增内联 `onclick=` 以维持严格 CSP。

---

## 6. 常用门禁校验命令

```bash
# 1. 校验当前不在受保护主分支
python3 scripts/agent_guard.py check-branch

# 2. 校验隐私红线（无个人数据/密钥被暂存或跟踪）
python3 scripts/agent_guard.py check-privacy

# 3. 校验指定 Spec 目录四件套完整性
python3 scripts/agent_guard.py check-spec specs/m0-governance

# 4. 校验 Claude 终审文档（排除 docs/reviews/ 比对代码一致性）
python3 scripts/agent_guard.py check-review docs/reviews/phase-0-review.md

# 5. 合并 main 前的完整发布门禁（含主管签发 + 单测全跑）
python3 scripts/agent_guard.py check-merge docs/reviews/phase-0-review.md

# 6. 安装本地 Git 防误推 main 钩子
python3 scripts/agent_guard.py install-hooks

# 7. 开发方：两种环境跑全量测试并记账（提审前）
python3 scripts/agent_guard.py run-tests

# 8. 开发方：提审前自检（不通过不许提审，见 4.6）
python3 scripts/agent_guard.py check-submit docs/reviews/phase-<id>-review.md

# 9. 开发方：用一次性本地示例账号截手机端 375 / 桌面端 1440 截图（见 4.6 第 5 条）
python3 scripts/agent_guard.py screenshot --phase phase-<id> --page home=/
```
