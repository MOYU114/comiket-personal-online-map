# 测试记录

- `node --check static/core/route_native.js static/app.js`：通过。
- `tests/test_m3_android_offline.py`（含新增 `test_t3_5_native_offline_gsheet_pull_and_csv_export`）：通过。
- `scripts/agent_guard.py check-spec specs/fix-android-offline-sync` & `check-privacy`：通过。
- 双环境全量单测（`without-pymupdf` 56 模块 + `with-pymupdf` 56 模块）：全部通过。
