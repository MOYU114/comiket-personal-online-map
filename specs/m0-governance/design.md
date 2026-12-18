# M0 · 研发治理与门禁系统 — 详细设计

## 1. 组件设计
1. **`AGENTS.md`**：放置在仓库根目录，供所有 Coding Agent 启动时自动加载。
2. **`scripts/agent_guard.py`**：零第三方依赖（仅 Python 标准库），通过 `subprocess` 调用 `git` 与 `unittest`：
   - `parse_frontmatter()`：解析评审文档顶部 YAML Frontmatter（标量、布尔、单层列表）；
   - `non_review_diff_since(reviewed_commit, target_ref)`：先验证 `git merge-base --is-ancestor`，再对 `git diff --name-only <sha>..HEAD` 结果过滤掉 `docs/reviews/` 前缀；仅当非评审文件列表为空时通过；
   - `check_spec_dir()`：校验四件套文件均存在且内容长度 ≥ 40 字符；
   - `check_privacy()`：对 `git ls-files` 与 `git diff --cached --name-only` 检查敏感文件正则；
   - `install_hooks()`：向 `.git/hooks/{pre-commit,pre-push}` 写入防直推 `main`/`master` 脚本（允许合并门禁通过后以 `ALLOW_MAIN_MERGE=1` 显式放行）。
3. **`.github/workflows/ci-release.yml`**：在 `push`/`pull_request` 上执行 `check-privacy`、`check-spec`、`unittest` 与 `node --check`。

## 2. 边界与异常处理
- 若 `reviewed_commit` 非法或不属于当前分支祖先，立即拒绝并输出明确报错；
- 若在 Claude 签发后有人修改了代码但未改 `reviewed_commit`，`non_review_diff_since` 会精确列出被篡改的文件路径；
- 评审循环上限 5 轮，防止跨 Agent 死循环消耗配额。
