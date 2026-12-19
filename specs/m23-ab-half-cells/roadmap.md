# M23 · Task Roadmap（执行留痕）

分支：`feat/m23-ab-half-cells`，从最新 `origin/main`（`942e994`）切出；worktree 位于 `~/comiket-worktrees/feat-m23-ab-half-cells`。
scope: `venue`。不并入 `feat/venue-followups`（该 worktree 有其它 Agent 的在途未提交改动），单独提审以便一单一基线独立合入。

- [x] T01 梳理需求、定位生成逻辑与四个消费方，读完 `AGENTS.md` 治理约束。
- [x] T02 落盘 Spec 四件套（requirements / design / roadmap / testing）与 `design/` 截图证据。
- [x] T03 校验重算来源：本地 `C109Map_all_B4.pdf` 拆分 3 页，确认原生成脚本逐格复现现有 `booth_cells_C109.json`（`cells` 完全相等）。
- [x] T04 `backend/cell_geometry.py` 新增 `ISLAND_RING_CELL_DIRS` / `island_half_cell_dir()` 并写清 M23 契约。
- [x] T05 `scripts/build_booth_cells.py` 按岛顶端/底端行选竖切 `dir`，三张图全部重算（1116 格变化，仅 `dir`/`a`/`b`）。
- [x] T06 同步 `scripts/verify_booth_cells.py` 的 10 条角格 SPOT_CHECKS。
- [x] T07 修复 `scripts/export_golden_vectors.py` 的 legacy parity 配置并重导 `tests/fixtures/golden_vectors.json`。
- [x] T08 同步 4 个既有测试文件中受新方向影响的取样/期望值。
- [x] T09 新增 `tests/test_m23_ab_half_cells.py`：截图岛 14 格逐格断言、全 279 岛结构断言、4701 格全表不变量、壁摊/门摊用例、四个消费方用例、helper 边界。
- [x] T10 全量测试：装 / 不装 PyMuPDF 两种环境。
- [x] T11 浏览器截图对比修正前后（Playwright + 本机 Chrome，裁切到截图岛），证据存入 `design/`。
- [x] T12 更新 `specs/README.md` 索引；`docs/reviews/README.md` 无需改动（协议未变）。
- [ ] T13 合入 `test/integration` 并在**同一次推送**带上 `docs/reviews/phase-m23-review.md`（`READY_FOR_REVIEW`，`reviewed_commit` = 特性分支提交），不推 main、不改 `supervisor_signoff`。

## R1 离线存量坐标

- [x] 文件 SQLite 旧行复现，核对新建路线和回退，双环境回归。
