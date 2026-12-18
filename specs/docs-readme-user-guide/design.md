# 文档 · README 改写为中文用户指南 — 设计

- README 结构：徽章 → 一句话介绍 → 功能列表 → 使用指南（第 1–5 步 + 手机）→ 自己部署 → 更多文档表 → 常见问题 → 免责声明。
- 按钮名称直接取自 `static/index.html`，保证用户照着找得到。
- 只有在部署方配置后才会出现的功能（Google 登录、从云盘选择表格）在 README 中注明前提。
- 原 README 的技术段落按主题拆到 `docs/deployment.md`、`docs/development.md`、`docs/api.md`；开发计划汇总进 `docs/roadmap.md`，详细进度仍以 `specs/README.md` 为准。
- Stars 徽章使用 shields.io：`https://img.shields.io/github/stars/MOYU114/comiket-personal-online-map?style=social`。
