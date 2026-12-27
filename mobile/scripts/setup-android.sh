#!/usr/bin/env bash
set -euo pipefail

# Bootstrap and build the offline Android APK from synced web assets (used by CI & local devs).
# Supports release signing when ANDROID_BUILD_TYPE=release or ANDROID_KEYSTORE_PATH is set;
# defaults to debug APK for local development when no signing keystore is configured.
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
MOBILE_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
REPO_ROOT="$(cd "${MOBILE_DIR}/.." && pwd)"

BUILD_TYPE_RAW="${ANDROID_BUILD_TYPE:-}"
if [[ -z "${BUILD_TYPE_RAW}" ]]; then
  if [[ -n "${ANDROID_KEYSTORE_PATH:-}" ]]; then
    BUILD_TYPE="release"
  else
    BUILD_TYPE="debug"
  fi
else
  BUILD_TYPE="$(printf '%s' "${BUILD_TYPE_RAW}" | tr '[:upper:]' '[:lower:]')"
fi

if [[ "${BUILD_TYPE}" != "debug" && "${BUILD_TYPE}" != "release" ]]; then
  echo "[mobile] ERROR: Unsupported ANDROID_BUILD_TYPE='${BUILD_TYPE_RAW}' (expected 'debug' or 'release')" >&2
  exit 1
fi

if [[ "${BUILD_TYPE}" == "release" ]]; then
  missing_vars=()
  [[ -n "${ANDROID_KEYSTORE_PATH:-}" ]] || missing_vars+=("ANDROID_KEYSTORE_PATH")
  [[ -n "${ANDROID_KEYSTORE_PASSWORD:-}" ]] || missing_vars+=("ANDROID_KEYSTORE_PASSWORD")
  [[ -n "${ANDROID_KEY_ALIAS:-}" ]] || missing_vars+=("ANDROID_KEY_ALIAS")
  [[ -n "${ANDROID_KEY_PASSWORD:-}" ]] || missing_vars+=("ANDROID_KEY_PASSWORD")
  if [[ ${#missing_vars[@]} -gt 0 ]]; then
    echo "[mobile] ERROR: Release build requires signing env vars: ${missing_vars[*]}" >&2
    exit 1
  fi
  if [[ ! -f "${ANDROID_KEYSTORE_PATH}" || ! -r "${ANDROID_KEYSTORE_PATH}" ]]; then
    echo "[mobile] ERROR: Keystore file not found or unreadable: ${ANDROID_KEYSTORE_PATH}" >&2
    exit 1
  fi
fi

echo "[mobile] 1/5 Syncing static web assets & anonymous config into mobile/www..."
python3 "${REPO_ROOT}/scripts/sync_mobile_assets.py"

cd "${MOBILE_DIR}"

echo "[mobile] 2/5 Installing Capacitor dependencies..."
if [[ -f package-lock.json ]]; then
  npm ci
else
  npm install --no-audit --no-fund
fi

echo "[mobile] 3/5 Generating/syncing Capacitor Android project..."
if [[ ! -d android ]]; then
  npx cap add android
fi
npx cap sync android

APP_BUILD_GRADLE="${MOBILE_DIR}/android/app/build.gradle"
SIGNING_APPLY_LINE='apply from: "../../scripts/release-signing.gradle"'
if ! grep -Fq "${SIGNING_APPLY_LINE}" "${APP_BUILD_GRADLE}"; then
  printf '\n%s\n' "${SIGNING_APPLY_LINE}" >> "${APP_BUILD_GRADLE}"
fi

cd android
chmod +x ./gradlew

if [[ "${BUILD_TYPE}" == "release" ]]; then
  echo "[mobile] 4/5 Building signed Android Release APK via Gradle..."
  ANDROID_BUILD_TYPE="release" ./gradlew assembleRelease
  APK_PATH="${MOBILE_DIR}/android/app/build/outputs/apk/release/app-release.apk"
else
  echo "[mobile] 4/5 Building Android Debug APK via Gradle..."
  ./gradlew assembleDebug
  APK_PATH="${MOBILE_DIR}/android/app/build/outputs/apk/debug/app-debug.apk"
fi

if [[ ! -f "${APK_PATH}" ]]; then
  echo "[mobile] ERROR: Expected APK not found at ${APK_PATH}" >&2
  exit 1
fi

if [[ "${BUILD_TYPE}" == "release" ]]; then
  echo "[mobile] 5/5 Verifying Release APK signature (v1 + v2 + v3, non-debug certificate)..."
  APKSIGNER="$(command -v apksigner 2>/dev/null || true)"
  if [[ -z "${APKSIGNER}" ]]; then
    SDK_DIR="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
    if [[ -n "${SDK_DIR}" && -d "${SDK_DIR}/build-tools" ]]; then
      APKSIGNER="$(find "${SDK_DIR}/build-tools" -maxdepth 2 -type f -name apksigner 2>/dev/null | sort -V | tail -n 1 || true)"
    fi
  fi

  if [[ -n "${APKSIGNER}" ]]; then
    VERIFY_OUT="$("${APKSIGNER}" verify --verbose --print-certs "${APK_PATH}")"
    printf '%s\n' "${VERIFY_OUT}"
    for scheme in \
      "Verified using v1 scheme (JAR signing): true" \
      "Verified using v2 scheme (APK Signature Scheme v2): true" \
      "Verified using v3 scheme (APK Signature Scheme v3): true"; do
      if ! printf '%s\n' "${VERIFY_OUT}" | grep -Fq "${scheme}"; then
        echo "[mobile] ERROR: Release APK failed signature scheme check: ${scheme}" >&2
        exit 1
      fi
    done
    if printf '%s\n' "${VERIFY_OUT}" | grep -Fq "CN=Android Debug"; then
      echo "[mobile] ERROR: Release APK is unexpectedly signed with CN=Android Debug" >&2
      exit 1
    fi
  else
    jarsigner -verify "${APK_PATH}"
    CERT_OUT="$(keytool -printcert -jarfile "${APK_PATH}")"
    printf '%s\n' "${CERT_OUT}"
    if printf '%s\n' "${CERT_OUT}" | grep -Fq "CN=Android Debug"; then
      echo "[mobile] ERROR: Release APK is unexpectedly signed with CN=Android Debug" >&2
      exit 1
    fi
  fi
else
  echo "[mobile] 5/5 Debug APK build complete (for distribution, build with ANDROID_BUILD_TYPE=release)."
fi

if [[ -n "${APK_OUTPUT_PATH:-}" ]]; then
  mkdir -p "$(dirname "${APK_OUTPUT_PATH}")"
  cp -f "${APK_PATH}" "${APK_OUTPUT_PATH}"
  echo "[mobile] Copied APK -> ${APK_OUTPUT_PATH}"
fi

echo "[mobile] SUCCESS: Built offline ${BUILD_TYPE} APK -> ${APK_PATH}"
