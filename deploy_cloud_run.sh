#!/usr/bin/env bash
set -euo pipefail

# Usage (Option 1 — Using your working AI Studio / Gemini Live key):
#   export PROJECT_ID="866990180798"   # or your GCP Project ID
#   export GEMINI_API_KEY="AQ...."
#   ./deploy_cloud_run.sh
#
# Usage (Option 2 — Using Vertex AI directly):
#   export PROJECT_ID="your-gcp-project-id"
#   export USE_VERTEX_AI="true"
#   ./deploy_cloud_run.sh

PROJECT_ID="${PROJECT_ID:-gen-lang-client-0530914396}"
REGION="${REGION:-us-central1}"
SERVICE_NAME="${SERVICE_NAME:-vyaparvaani}"
USE_VERTEX_AI="${USE_VERTEX_AI:-false}"

echo "Enabling Cloud Run & Cloud Build APIs on project ${PROJECT_ID}..."
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  aiplatform.googleapis.com \
  --project="${PROJECT_ID}"

if [[ "${USE_VERTEX_AI}" == "true" ]]; then
  ENV_VARS="USE_VERTEX_AI=true,GOOGLE_CLOUD_PROJECT=${PROJECT_ID},GOOGLE_CLOUD_LOCATION=${REGION},GEMINI_LIVE_MODEL=gemini-live-2.5-flash-native-audio"
else
  GEMINI_API_KEY="${GEMINI_API_KEY:?Set GEMINI_API_KEY or set USE_VERTEX_AI=true}"
  ENV_VARS="USE_VERTEX_AI=false,GEMINI_API_KEY=${GEMINI_API_KEY},GEMINI_API_VERSION=v1alpha,GEMINI_LIVE_MODEL=gemini-2.5-flash-native-audio-preview-12-2025"
fi

echo "Deploying ${SERVICE_NAME} to Cloud Run (${REGION})..."
gcloud run deploy "${SERVICE_NAME}" \
  --source . \
  --project "${PROJECT_ID}" \
  --region "${REGION}" \
  --allow-unauthenticated \
  --session-affinity \
  --timeout 3600 \
  --memory 1Gi \
  --set-env-vars "${ENV_VARS}"
