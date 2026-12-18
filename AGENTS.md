# AGENTS.md — Comiket Planner 研发共识与多 Agent 协作约束

> **强制生效声明**：所有参与本仓库的 AI Agent（Antigravity / Swarm Workers / Claude Reviewer / Release Agent）与自动化脚本在读写代码、建分支、提审、合并、发布前，**必须完整遵守本文件全部约束**。门禁脚本 `scripts/agent_guard.py` 对核心规则执行程序级强制校验。

---

## 1. 端到端研发落地总流程（Reusable Spec-Coding Workflow）

```mermaid
flowchart TD
    Req["1. 需求梳理与模块拆分\n用户提出需求 → 拆解为独立 Feature"] --> Spec["2. Spec Coding 四件套落盘\nspecs/<feature>/\nrequirements.md · design.md · roadmap.md · testing.md\n(+ design/ 设计稿与 docs/design/ 总架构)"]
    Spec --> Branch["3. 独立特性分支开发\n从最新 main 切出 feat/<feature>\n(可由 Swarm 多 Worker 独立 workspace 并行开发)"]
    Branch --> SyncTest["4. 合并至测试分支 & 测试同步\n合入 test/integration\n运行全量测试并同步更新 specs/<feature>/testing.md"]
    SyncTest --> SubmitReview["5. 提审给 Claude 独立审核\n写入 docs/reviews/phase-N-review.md\nstatus: READY_FOR_REVIEW + reviewed_commit + tests_synced: true\n推送至 origin/test/integration"]
    SubmitReview --> ClaudeReview{"6. Claude 监听并审查\n对照代码 + Spec + testing.md"}
    ClaudeReview -->|"发现问题: status=CHANGES_REQUESTED"| AutoFix["7. Antigravity 监听并自主修复\n逐条修复 + 补测 + 更新 testing.md\n写入修复回复 + status=FIXED_READY_FOR_REVERIFY\n推送至 origin/test/integration"]
    AutoFix -->|"上限 5 轮防死循环"| ClaudeReview
    ClaudeReview -->|"全部通过: status=APPROVED_TERMINATE\n+ 独占一行终止标记"| GuardCheck["8. agent_guard.py 门禁校验\n--no-renames 仅比较代码变更(排除 docs/reviews/)\ngit show 读取 target_ref 评审单 + Spec + 隐私 + 单测"]
    GuardCheck --> Supervisor{"9. 主管(jing)终审核对\n呈报 Spec + testing.md + Claude 评审记录"}
    Supervisor -->|"有补充意见"| AutoFix
    Supervisor -->|"jing 批准合入 main"| MergeMain["10. Claude（reviewer）执行 test/integration → main 合并\n(通过 agent_guard.py check-merge / CI main-merge-gate)\nAntigravity 不操作 main 也不修改 supervisor_signoff"]
    MergeMain --> NotifyUser["11. Claude 通知主管（附 GitHub 对比链接）并通知 Antigravity\nAntigravity git fetch origin 同步 main 后继续下一阶段 / 按需触发发布 Agent"]
```

---

## 2. Git 分支治理硬约束（绝对红线）

1. **禁止直接操作 `main` / `master`**：
   - 任何 Agent **严禁**直接在 `main`（或 `master`）分支上进行开发提交或强制推送（`git push --force`）。
   - 仅当某个 Phase 通过 **测试全绿 + Claude `APPROVED_TERMINATE` + 主管 `supervisor_signoff: APPROVED` + `scripts/agent_guard.py check-merge`** 后，才允许将 `test/integration` 合并至 `main`。
2. **一需求一分支**：
   - 必须从最新 `main` 拉出独立分支：
     - 功能分支：`feat/<module-id>-<short-name>`（例：`feat/m1-mobile-ui`、`feat/m2-vector-map`）
     - 缺陷修复：`fix/<short-name>`
     - 工程治理：`chore/<short-name>`（例：`chore/m0-agent-governance`）
3. **集成测试分支（`test/integration`）**：
   - 所有特性分支开发完成且本地自测通过后，统一合入 `test/integration` 做跨模块集成测试与回归，严禁跳过 `test/integration` 直接合并 `main`。
4. **Swarm 并行隔离原则**：
   - 启动 Swarm 并行开发多个模块时，每个写代码 Worker 必须使用隔离工作区（`workspace: "share"`）并锁定各自的特性分支；
   - 由 Coordinator 统一负责将各特性分支合入 `test/integration`、解决冲突、跑全量回归并更新测试与评审文档。

---

## 3. Spec Coding 按功能分目录留痕规范

每个功能/模块必须在 `specs/<feature>/` 下独立建文件夹，**先有 Spec 设计，再写代码，全程留痕**：

```text
comiket-planner/
├── AGENTS.md                        # 本文件：全局协作与研发约束
├── scripts/agent_guard.py           # 自动化门禁校验脚本
├── docs/
│   ├── design/                      # 跨模块整体架构图与交互设计稿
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
  - 开发前完成 `requirements.md`、`design.md`、`roadmap.md`；
  - 每次向 `test/integration` 提审或修复后，必须同步更新对应模块的 `testing.md`（写明最新 commit、测试命令、通过项数与新增回归用例）；
  - **归档机制**：功能正式合入 `main` 后，不再堆积在 `specs/` 根目录，须随后续分支迁移至 `specs/archive/<feature>/` 并更新 `specs/README.md`；`scripts/agent_guard.py check-spec` 自动兼容 `specs/<feature>` 与 `specs/archive/<feature>`，确保历史评审单与 CI 校验持续通过。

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
reviewed_commit: <被审代码提交的 SHA（非 review 文档提交）>
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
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

> **角色写权限硬隔离（严禁越权自签与越权合入 `main`）**：
> - **Antigravity（implementer）职责边界**：仅负责功能分支开发 → 合入 `test/integration` → 测试全绿后提审（`status: READY_FOR_REVIEW`）→ 按 Claude 意见修复（`FIXED_READY_FOR_REVERIFY`）；**严禁执行 `test/integration → main` 合并，严禁自行写入 `APPROVED_TERMINATE`，严禁修改 `supervisor_signoff`**。
> - **Claude（reviewer）职责边界**：负责独立审查、写入 `APPROVED_TERMINATE` + 独占一行终止标记；经主管（jing）同意后，**由 Claude 负责执行 `test/integration → main` 的合入**（并同步记录 `supervisor_signoff: APPROVED` / 通过 `check-merge` 门禁），随后通过 jing 通知 Antigravity。

### 4.3 `reviewed_commit` 代码一致性校验规则（关键门禁语义）
> **为什么必须排除 `docs/reviews/`**：Claude 提交评审意见与 `APPROVED_TERMINATE` 到 `docs/reviews/phase-N-review.md` 时，Git `HEAD` 会前进一步。若直接比较 `reviewed_commit == HEAD` 会导致永远校验失败。

- **严格门禁语义**（由 `scripts/agent_guard.py check-review` 与 CI `main-merge-gate` 共同强制执行）：
  1. 拒绝工作区存在未提交改动的评审单，并严格通过 `git show <target_ref>:<review_file>` 读取已提交版本（防止未提交的本地篡改绕过）；
  2. 校验正文存在**独占一行**的终止标记（`^<!-- TERMINATE_REVIEW_LOOP: APPROVED -->\s*$`）；
  3. `reviewed_commit` 必须是 `<target_ref>` 的祖先提交（`git merge-base --is-ancestor`）；
  4. 执行 `git diff --no-renames --name-only <reviewed_commit>..<target_ref>`（显式关闭重命名检测，防止 `git mv code.py docs/reviews/` 绕过），过滤掉 `docs/reviews/` 前缀后，**剩余非评审文件列表必须为空**；
  5. 推荐在 GitHub 仓库开启 `main` 分支保护（必须走 PR、必须通过 `verify` 与 `main-merge-gate` CI 校验、禁止强推）。

### 4.4 同步方式、监听、防死循环与主管终审
1. **GitHub 远端同步约定（独立 Worktree 零冲突）**：
   - Claude 在独立的审核 worktree 中**仅修改 `docs/reviews/`**，提交后推送至 `origin/test/integration`，不在实现方目录直接读写；
   - Antigravity 每次代码/测试完成后必须先 `git push origin test/integration`；
   - Antigravity 每次读取或更新评审文档前，必须先执行 `git pull --rebase origin test/integration`，杜绝合并冲突。
2. **监听方式**：使用 Antigravity 内置定时调度（`schedule`）定期 `git fetch origin` 检查 `origin/test/integration` 上 `docs/reviews/phase-<N>-review.md` 的状态变更，禁止空转 `sleep` 轮询。
3. **轮次上限**：单 Phase 最多自动往返 **5 轮**；超限或存在架构分歧时立即暂停并上报主管（jing）仲裁。
4. **主管终审、Claude 合入 `main` 与后续同步**：
   - **谁合入 `main`**：经主管（jing）确认，**`test/integration → main` 的合入统一由 Claude（reviewer）负责**；Antigravity 不再执行向 `main` 的合并，也不修改 `supervisor_signoff`。
   - **闭环步骤**：
     1. Antigravity 完成功能分支开发 → 合入 `test/integration` → 跑全量单测并更新 `specs/<feature>/testing.md` → 提审（`status: READY_FOR_REVIEW`）→ 按 Claude 意见修复（`FIXED_READY_FOR_REVERIFY`）；
     2. Claude 审核全部通过后签发 `APPROVED_TERMINATE` + 独占一行终止标记，并提请主管（jing）终审；
     3. 经 jing 同意后，**Claude 自己执行 `test/integration → main` 的合入**（通过 `agent_guard.py check-merge` / CI `main-merge-gate`），并通过 jing 向双方发送通知（附 GitHub 对比链接）；
     4. Antigravity 收到通知后，执行 `git fetch origin` 将 `main` 最新提交同步到工作分支（及 `test/integration`），再继续下一阶段开发（或按需调度发布 Agent 完成线上部署）。

---

## 5. 安全与隐私红线

- 严禁提交或打包进镜像的任何文件：`.env`、`data/booths.csv`、`data/*.db*`、`*.sa.json`、`credentials*.json`。
- 严禁在公开代码、配置、测试、Spec 或评审文档中写入真实个人邮箱、X 账号、私人 Google Sheet ID 或 GCP 密钥。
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
```
