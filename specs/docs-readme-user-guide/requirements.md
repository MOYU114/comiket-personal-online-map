# 文档 · README 改写为中文用户指南 — 需求文档

## 1. 目标
把根目录 `README.md` 从技术说明改写为面向普通用户的中文使用指南，技术内容移到 `docs/` 并在 README 中链接。

## 2. 范围
1. README：项目简介、GitHub Stars 徽章、功能介绍、分步使用指南（登录、添加摊位、地图与路线、会场使用、Google 表格同步、邮箱用户 CSV 导入导出、手机使用）、最简自部署、常见问题、文档索引、免责声明。
2. 技术内容迁移：
   - `docs/deployment.md`：环境变量、Docker、Cloud Run + GCS、Google 登录与云盘配置、Android 打包；
   - `docs/development.md`：技术概览、目录结构、开发与测试、换届更新、贡献流程；
   - `docs/api.md`：REST API 列表（按当前 `backend/server.py` 更新）；
   - `docs/roadmap.md`：已上线与计划中的功能。

## 3. 非目标
- 多语言（日文 / 英文）README，后续单独做。
- 不改任何代码。

## 4. 验收标准
- README 不出现接口、架构、算法等技术细节，用语面向普通用户；
- README 中每个按钮名称与当前界面一致；
- README 与 `docs/` 中所有相对链接指向存在的文件；
- 不包含真实个人邮箱、密钥或私人 Sheet ID。
