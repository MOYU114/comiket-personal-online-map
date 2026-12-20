# v1.0.0 文档结构与截图采集设计

## 文档分层
- `README.md`：精炼入口，聚焦一句话定位、主界面全景图、5 大特色速览表、本地 Python 与 Docker Compose 两种自部署方式、文档导航和精简 FAQ。
- `docs/user-guide.md`：按 5 大类别展开操作指南与真机效果截图。
- `docs/images/v1.0/`：存放 8 张纯 Mock 模拟数据截图（`01-main-workspace.png` 至 `07-mobile-view.png` 及 `06b-pdf-output.png`）。

## 脱敏保障
- 截图采用独立临时 SQLite 数据库与虚构用户 `Demo Planner`、虚构社团名（星海画廊、白夜工房等），不读取仓库或个人环境中的任何真实数据。
- `README.md` 明确提示本项目为本地/自部署开源工具，不指向任何私人 Cloud Run 实例。
