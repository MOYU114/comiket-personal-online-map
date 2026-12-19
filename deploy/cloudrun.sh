#!/usr/bin/env bash
set -euo pipefail

# One-command deploy to Google Cloud Run (defaults to Tokyo asia-northeast1).
#
# Usage:
#   ./deploy/cloudrun.sh <GCP_PROJECT_ID> [REGION] [SERVICE_NAME]
#
# Min instances is NOT set here on purpose: set it once on the service with
#   gcloud run services update <SERVICE> --region <REGION> --min=1
# (service-level, survives every deploy). Passing --min-instances here would
# override what the owner chose.
#
# Optional env vars passed through to Cloud Run:
#   GCS_BUCKET, GCS_DB_OBJECT, GOOGLE_OAUTH_CLIENT_ID,
#   ALLOW_REGISTRATION, CLOUD_RUN_SA

PROJECT_ID="${1:-${GCP_PROJECT_ID:-}}"
REGION="${2:-asia-northeast1}"
SERVICE_NAME="${3:-comiket-planner}"

if [[ -z "$PROJECT_ID" ]]; then
  echo "Usage: $0 <GCP_PROJECT_ID> [REGION=asia-northeast1] [SERVICE_NAME=comiket-planner]"
  exit 1
fi

ENV_PAIRS=("ALLOW_REGISTRATION=${ALLOW_REGISTRATION:-true}")
[[ -n "${GCS_BUCKET:-}" ]] && ENV_PAIRS+=("GCS_BUCKET=${GCS_BUCKET}")
[[ -n "${GCS_DB_OBJECT:-}" ]] && ENV_PAIRS+=("GCS_DB_OBJECT=${GCS_DB_OBJECT}")
[[ -n "${GOOGLE_OAUTH_CLIENT_ID:-}" ]] && ENV_PAIRS+=("GOOGLE_OAUTH_CLIENT_ID=${GOOGLE_OAUTH_CLIENT_ID}")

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
  --memory=256Mi \
  --set-env-vars="${ENV_STR}" \
  "${EXTRA_ARGS[@]}"

echo ""
echo "Done! Remember to:"
echo "  1. Grant your Cloud Run Service Account Storage Object Admin on GCS_BUCKET (if set)."
echo "  2. Share any personal Google Sheet with your Cloud Run Service Account email."
echo "  3. Add your Cloud Run URL to Authorized JavaScript origins if using GOOGLE_OAUTH_CLIENT_ID."
