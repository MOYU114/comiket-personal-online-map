# fix-nav-and-daily-regions 测试记录

## 计划
- Python 全量 unittest（PyMuPDF 可选依赖两种环境）。
- Node JS 核心回归：e123 横道、e7 斜道提取/投影/SVG、区域按天 outbox、缓存头。
- 真 Chrome 375px 与 1440px：1日目染色、切 2日目隔离、切回保留；東7 斜道显示和吸附。

## 执行记录
- 路网生成：`python3 scripts/build_nav_graph.py --verify`，`e123/e7/w12/s12` 均单连通且 0 碰撞；已重新导出 `tests/fixtures/golden_vectors.json`。
- 真 Chrome 回归：`outdir=$(mktemp -d /tmp/comiket-m30-browser.XXXXXX) && /opt/homebrew/bin/python3.14 tests/m30_preview.py "$outdir"`；375px 与 1440px 均通过 1日目染色、切换 2日目不串色、切回 1日目保留、离线编辑/重连/删除，以及東7斜道 16 条平行线、箭头和反向箭头渲染检查。
- 本地双环境门禁（提交 `c3712025570d4b6a8c9779ecc7ed63e6f7eed873`）：`uv run --no-project --offline --python 3.12 --with pymupdf python scripts/agent_guard.py run-tests`；`with-pymupdf` 55 个测试模块 + Node 检查通过（16s），`without-pymupdf` 55 个测试模块 + Node 检查通过（15s）。
- GitHub Actions：Run `50606805298` 成功；`without-pymupdf` job `156153863451` 与 `with-pymupdf` job `156153863700` 均通过。
