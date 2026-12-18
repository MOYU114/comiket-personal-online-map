# 需求文档：修复 GitHub Actions Android APK 构建与 Python 3.12 CI 阻塞（`fix/ci-android-sdk`）

## 1. 背景与问题现象
在 GitHub Actions（`CI & Multi-Platform Gate`，`.github/workflows/ci-release.yml`）中，`main` 分支的 `android-apk` 构建长期失败或被跳过，经排查存在**两处阻塞根因**：

1. **Android SDK 初始化步骤失效（直接阻塞 APK 构建）**：
   - `android-apk` 作业第 6 步使用已停止维护的 `android-actions/setup-android@v3`（仅声明 Node 20 运行时）。
   - GitHub Actions Runner 强制将 Node 20 Action 迁移到 Node 24 执行后，该 Action 直接执行失败；同时工作流中其余 Action（`checkout@v4`、`setup-python@v5`、`setup-node@v4`、`setup-java@v4`、`upload-artifact@v4`、`action-gh-release@v2`）也持续产生 Node 20 弃用告警。
2. **Python 3.12+ 浮点求和差异导致 `verify` 失败（连带跳过 `android-apk`）**：
   - `android-apk` 依赖 `needs: verify`，而 `verify` 在 `ubuntu-latest` 上运行 Python 3.12。
   - Python 3.12 将内置 `sum()` 的浮点累加升级为 Neumaier 补偿求和；`backend/cell_geometry.py` 的 `compute_badge_anchor()` 对 `東7 I-13a` 的 4 顶点 y 坐标执行 `sum(ys) / len(ys)` 时，在 Python 3.9–3.11 和 JavaScript `Array.prototype.reduce` 下结果为 `31.716250000000002`（四舍五入为 `31.7163`），但在 Python 3.12+ 下结果为精确 `31.71625`（银行家舍入为 `31.7162`），触发 `tests/test_m12_cell_highlight.py` 跨端数值一致性断言失败，`android-apk` 随之被跳过。

## 2. 目标
1. 移除对 `android-actions/setup-android@v3` 的依赖，改用 `ubuntu-latest` 预装 Android SDK 的原生 Shell 初始化脚本（零 Node 运行时依赖），稳定导出 `ANDROID_HOME` / `ANDROID_SDK_ROOT`、将 `sdkmanager` 与 `platform-tools` 加入 `PATH` 并接受 SDK 许可协议。
2. 将 `.github/workflows/ci-release.yml` 中全部第三方 Action 升级至官方原生支持 Node 24 的主版本标签，消除全部 Node 20 弃用告警。
3. 修复 `backend/cell_geometry.py` 中 `compute_badge_anchor()` 的浮点求和方式，使 Python 3.9、3.12、3.14 与浏览器/Node.js 的 `static/core/cell_geometry.js` 保持逐位一致。
4. 补充自动化单测，锁定工作流配置合规性与 Python/JS 跨版本数值一致性。

## 3. 非目标
- 不修改 `mobile/scripts/setup-android.sh` 的 APK 打包逻辑与 Capacitor 依赖版本。
- 不修改 `main-merge-gate` 的门禁语义或降低 `agent_guard.py` 校验强度。
- 不提交任何本地 DevOps 脚本、签名私钥或个人数据。

## 4. 验收标准
- [ ] `.github/workflows/ci-release.yml` 不再引用 `android-actions/setup-android` 或任何仅支持 Node 20 的旧版 Action 标签。
- [ ] `android-apk` 作业具备原生 Android SDK 检测、`GITHUB_ENV`/`GITHUB_PATH` 导出、`sdkmanager --licenses` 容错接收与明确错误退出。
- [ ] `python3 -m unittest discover -s tests` 在 Python 3.9 与 Python 3.14（含 Python 3.12+ Neumaier `sum()` 语义）下均全量绿灯。
- [ ] `fix/ci-android-sdk` 推送至 GitHub 后，GitHub Actions 的 `verify` 作业（Python 3.12 + Node 22）实测绿灯且无 Node 20 弃用告警。
- [ ] 通过 `agent_guard.py check-branch`、`check-privacy`、`check-spec specs/fix-ci-android-sdk`。
