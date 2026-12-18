# 详细设计文档：`fix/ci-android-sdk`

## 1. `.github/workflows/ci-release.yml` 改造设计

### 1.1 原生 Android SDK 初始化（替代 `android-actions/setup-android@v3`）
GitHub 托管的 `ubuntu-latest`（Ubuntu 24.04）镜像已预装完整 Android SDK（默认路径 `/usr/local/lib/android/sdk`）与 `cmdline-tools`。改为原生 Bash 步骤：

```bash
SDK_DIR="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-/usr/local/lib/android/sdk}}"
if [ ! -d "$SDK_DIR" ]; then
  echo "ERROR: Android SDK directory not found at $SDK_DIR" >&2
  exit 1
fi
echo "ANDROID_HOME=$SDK_DIR" >> "$GITHUB_ENV"
echo "ANDROID_SDK_ROOT=$SDK_DIR" >> "$GITHUB_ENV"

SDKMANAGER="$(find "$SDK_DIR/cmdline-tools" -maxdepth 3 -type f -name sdkmanager 2>/dev/null | sort -V | tail -n 1 || true)"
if [ -z "$SDKMANAGER" ]; then
  echo "ERROR: sdkmanager not found under $SDK_DIR/cmdline-tools" >&2
  exit 1
fi
echo "$(dirname "$SDKMANAGER")" >> "$GITHUB_PATH"
echo "$SDK_DIR/platform-tools" >> "$GITHUB_PATH"

set +o pipefail
yes | "$SDKMANAGER" --sdk_root="$SDK_DIR" --licenses >/dev/null
rc=${PIPESTATUS[1]}
set -o pipefail
if [ "$rc" -ne 0 ]; then
  echo "ERROR: sdkmanager --licenses failed with exit code $rc" >&2
  exit "$rc"
fi
```

**关键边界处理**：
- GitHub Actions 默认以 `bash -e -o pipefail` 运行脚本；`yes | sdkmanager --licenses` 在 `sdkmanager` 读完许可关闭 stdin 后会向 `yes` 发送 `SIGPIPE`（退出码 `141`）。通过局部 `set +o pipefail` + 检查 `${PIPESTATUS[1]}`，既避免 `SIGPIPE` 误报失败，又不会吞掉 `sdkmanager` 本身的非零退出码。
- 使用 `find ... | sort -V | tail -n 1` 动态定位最新 `cmdline-tools` 下的 `sdkmanager`，兼容镜像目录版本升级（`latest` 或数字版本号目录）。

### 1.2 全量升级至 Node 24 原生官方 Action 标签
逐个核实 `action.yml` 的 `runs.using` 字段后升级：
- `actions/checkout@v4` → `actions/checkout@v6`（`node24`）
- `actions/setup-python@v5` → `actions/setup-python@v6`（`node24`）
- `actions/setup-node@v4` → `actions/setup-node@v6`（`node24`）
- `actions/setup-java@v4` → `actions/setup-java@v5`（`node24`）
- `actions/upload-artifact@v4` → `actions/upload-artifact@v6`（`node24`）
- `softprops/action-gh-release@v2` → `softprops/action-gh-release@v3`（`node24`）

## 2. `backend/cell_geometry.py` 跨 Python 版本浮点一致性修复

### 2.1 根因分析
`compute_badge_anchor()`（第 341–342 行）计算多边形质心：
```python
cx = sum(xs) / len(xs)
cy = sum(ys) / len(ys)
```
对 `東7 I-13a` 的半格多边形 `ys = [31.4015, 31.4015, 32.031, 32.031]`：
- Python 3.9–3.11 与 JS `ys.reduce((a, b) => a + b, 0)`：严格按从左到右 IEEE-754 双精度加法累加，得到 `126.86500000000001 / 4 = 31.716250000000002` → `round(..., 4) == 31.7163`。
- Python 3.12+：`sum()` 内部改用 Neumaier 补偿求和，得到精确 `126.865 / 4 = 31.71625` → 银行家舍入 `round(31.71625, 4) == 31.7162`，与 JS 偏差 `0.0001`。

### 2.2 修复方案
在 `backend/cell_geometry.py` 新增 5 行纯函数 `_ieee_sum(values: Sequence[float]) -> float`，显式按从左到右 IEEE-754 双精度加法累加，替换 `compute_badge_anchor()` 中的 `sum(xs)` 与 `sum(ys)`。该实现：
- 不依赖 Python 版本对内置 `sum()` 的优化策略变化，在 Python 3.9 / 3.12 / 3.14 及 JavaScript V8/SpiderMonkey/JavaScriptCore 下结果严格逐位一致；
- 改动面极小、零性能开销、不影响任何既有几何语义与接口签名。

## 3. 风险与回滚
- **风险**：极低。CI 工作流变更仅影响 GitHub Actions 执行环境；`cell_geometry.py` 改动使 Python 3.12+ 行为恢复与 Python 3.9 及前端 JS 一致。
- **回滚**：标准单提交回退即可恢复。
