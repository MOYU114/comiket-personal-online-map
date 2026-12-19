---
phase: phase-m32
scope: venue
scope_exempt: "backend/booth_identity.py、backend/catalog_csv.py、static/core/booth_selector.js、static/core/catalog_csv.js 同步南馆编号校验及导入；.gitignore、scripts/fetch_maps.py、scripts/build_booth_cells.py、scripts/verify_booth_cells.py 与 static/core/coords.js 用于四图来源、生成、校验和坐标一致性。"
specs:
  - specs/m32-hall-registry
branch: test/integration
reviewed_commit: 2263fbfd016b110d50c4cff2c0c97ceefbff31d7
round: 1
status: READY_FOR_REVIEW
tests_synced: true
supervisor_signoff: PENDING
reviewer: claude
implementer: antigravity
spec_partial: false
release_revision: ""
release_url: ""
updated_at: 2026-12-20T06:06:54+08:00
---

# M32 C109 四图注册与南馆摊格

基于 f7396a5f401b5c77f07073d84353040c95ea21c7，无未合入功能依赖。第四页南馆 900 格，前三图保留 4701 格。请核对四图显示、编号缺口、导入和 M30 区域兼容。M33 路网与 M36 离线缓存另验。

详见 specs/m32-hall-registry/testing.md。补测试记录后在上述 reviewed_commit 重跑 COMIKET_PERF_STRICT=1 python3 scripts/agent_guard.py run-tests 两环境全量通过，保留 40 摊 <500ms；GitHub verify 两环境成功（155944707037、155944706921）。未附双端截图。架构及 API 文档已同步，未修改部署依赖。
