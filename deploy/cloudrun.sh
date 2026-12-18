#!/usr/bin/env bash
set -euo pipefail

# One-command deploy to Google Cloud Run (defaults to Tokyo asia-northeast1).
#
# Usage:
#   ./deploy/cloudrun.sh <GCP_PROJECT_ID> [REGION] [SERVICE_NAME]
#
# Optional env vars passed through to Cloud Run:
#   APP_USERNAME, APP_PASSWORD, GOOGLE_DRIVE_FILE_ID, GOOGLE_SHEET_ID,
#   GOOGLE_SHEET_TAB, AUTO_SYNC_CLOUD, CLOUD_RUN_SA

PROJECT_ID="${1:-${GCP_PROJECT_ID:-}}"
REGION="${2:-asia-northeast1}"
SERVICE_NAME="${3:-comiket-planner}"

if [[ -z "$PROJECT_ID" ]]; then
  echo "Usage: $0 <GCP_PROJECT_ID> [REGION=asia-northeast1] [SERVICE_NAME=comiket-planner]"
  exit 1
fi

ENV_PAIRS=("AUTO_SYNC_CLOUD=${AUTO_SYNC_CLOUD:-true}")
[[ -n "${APP_USERNAME:-}" ]] && ENV_PAIRS+=("APP_USERNAME=${APP_USERNAME}")
[[ -n "${APP_PASSWORD:-}" ]] && ENV_PAIRS+=("APP_PASSWORD=${APP_PASSWORD}")
[[ -n "${GOOGLE_DRIVE_FILE_ID:-}" ]] && ENV_PAIRS+=("GOOGLE_DRIVE_FILE_ID=${GOOGLE_DRIVE_FILE_ID}")
[[ -n "${GOOGLE_DRIVE_FOLDER_ID:-}" ]] && ENV_PAIRS+=("GOOGLE_DRIVE_FOLDER_ID=${GOOGLE_DRIVE_FOLDER_ID}")
[[ -n "${GOOGLE_SHEET_ID:-}" ]] && ENV_PAIRS+=("GOOGLE_SHEET_ID=${GOOGLE_SHEET_ID}")
[[ -n "${GOOGLE_SHEET_TAB:-}" ]] && ENV_PAIRS+=("GOOGLE_SHEET_TAB=${GOOGLE_SHEET_TAB}")

ENV_STR="$(IFS=,; echo "${ENV_PAIRS[*]}")"

EXTRA_ARGS=()
if [[ -n "${CLOUD_RUN_SA:-}" ]]; then
  EXTRA_ARGS+=("--service-account=${CLOUD_RUN_SA}")
fi

echo "Deploying ${SERVICE_NAME} to Google Cloud Run (${PROJECT_ID} / ${REGION})..."
gcloud run deploy "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --source="." \
  --allow-unauthenticated \
  --max-instances=1 \
  --min-instances=0 \
  --memory=256Mi \
  --set-env-vars="${ENV_STR}" \
  "${EXTRA_ARGS[@]}"

echo ""
echo "Done! Remember to share your Google Drive file / Google Sheet with your Cloud Run Service Account email."
