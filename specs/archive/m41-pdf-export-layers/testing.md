# M41 测试记录

## 覆盖

- `tests/test_m41_pdf_export_layers.py`：GET/POST 默认与五项开关解析、矢量绘制差异、分区名称与 CJK 标签、关闭动线、带/不带 `day` 的区域 schema、南馆 `s12`。
- `tests/m41_pdf_export_browser.js`：真实 Chrome 375px/1440px 弹窗布局、五个开关默认同步、POST body 五项参数与 HTTP 200 PDF。
- 全量门禁：without-pymupdf、with-pymupdf、`check-spec`、`check-privacy`、Node 语法检查。

## 本地执行记录

- `/opt/homebrew/bin/python3.14 scripts/agent_guard.py run-tests --env without-pymupdf --no-record --jobs 2`：全部模块通过。
- `uv run --no-project --offline --python 3.12 --with pymupdf python scripts/agent_guard.py run-tests --env current --no-record --jobs 2`：全部模块通过。
- `NODE_PATH="$HOME/.cache/comiket-playwright/node_modules" node tests/m41_pdf_export_browser.js`：真实 Chrome 375px/1440px 通过。
- `/opt/homebrew/bin/python3.14 scripts/agent_guard.py check-spec specs/m41-pdf-export-layers`：通过。
- `/opt/homebrew/bin/python3.14 scripts/agent_guard.py check-privacy`、`node --check static/app.js tests/m41_pdf_export_browser.js`：通过。

## 远端执行记录

首次特性提交 `8bcde0b6100e4d4d824da2d93e69f23d56041eaf` 的 GitHub Actions run `50606452245` 已完成：`with-pymupdf` job `156152736489` 成功，`without-pymupdf` job `156152736897` 成功。文档同步提交后将以最终 SHA 重新触发并记录双环境 CI。
