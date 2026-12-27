# Task Roadmap：fix-android-release-signing

- [x] **T1**：生成匿名项目 Release Keystore（本地仓外保存）并配置 GitHub Actions 签名 Secrets。
- [x] **T2**：完成 `specs/fix-android-release-signing/` 四件套（`requirements.md`、`design.md`、`roadmap.md`、`testing.md`）。
- [x] **T3**：新增 `mobile/scripts/release-signing.gradle`，改造 `mobile/scripts/setup-android.sh` 支持 Release/Debug 双模式与构建后 `apksigner` 验签。
- [x] **T4**：改造 `.github/workflows/ci-release.yml` 的 `android-apk` Job（Release 签名解码、版本标签硬门禁、版本名/码派生、临时密钥清理、Release 附件命名）。
- [x] **T5**：更新 `.gitignore`、`scripts/agent_guard.py` 密钥拦截规则及 `docs/deployment.md` 说明。
- [x] **T6**：补充回归单元测试（`tests/test_ci_workflow.py`、`tests/test_agent_guard.py`），运行本地全量测试并在 GitHub Actions 实测 `android-apk` 构建与验签。
- [x] **T7**：合入 `test/integration` 并提交 `docs/reviews/phase-fix-android-release-signing-review.md` 提审。
