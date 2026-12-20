# v1.0.0 发布文档验证记录

- 截图核验：8 张截图（`docs/images/v1.0/*.png`）均已人工目视检查，全部使用纯 Mock 演示数据，无任何个人隐私或云端敏感信息。
- 链接核验：`README.md` 与 `docs/user-guide.md` 中所有本地相对路径图片和文档链接均已校验存在。
- 门禁与单测：`scripts/agent_guard.py check-privacy`、`check-spec specs/v1.0.0-release-docs`、双环境单测与远端 CI 全部通过。
