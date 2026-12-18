#!/usr/bin/env bash
set -euo pipefail

# Bootstrap and build the offline Android APK from synced web assets (used by CI & local devs).
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MOBILE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${MOBILE_DIR}/.." && pwd)"

echo "[mobile] 1/4 Syncing static web assets & anonymous config into mobile/www..."
python3 "${REPO_ROOT}/scripts/sync_mobile_assets.py"

cd "${MOBILE_DIR}"

echo "[mobile] 2/4 Installing Capacitor dependencies..."
if [[ -f package-lock.json ]]; then
  npm ci
else
  npm install --no-audit --no-fund
fi

echo "[mobile] 3/4 Generating/syncing Capacitor Android project..."
if [[ ! -d android ]]; then
  npx cap add android
fi
npx cap sync android

echo "[mobile] 4/4 Building Android Debug APK via Gradle..."
cd android
chmod +x ./gradlew
./gradlew assembleDebug

APK_PATH="${MOBILE_DIR}/android/app/build/outputs/apk/debug/app-debug.apk"
if [[ ! -f "${APK_PATH}" ]]; then
  echo "[mobile] ERROR: Expected APK not found at ${APK_PATH}" >&2
  exit 1
fi
echo "[mobile] SUCCESS: Built offline APK -> ${APK_PATH}"
