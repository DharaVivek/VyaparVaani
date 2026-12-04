# VyaparVaani — Real-Time Voice-to-Action MSME Ops Copilot
**Team Agent Zero** • Team Leader: **Dhara Vivek Samineni**

VyaparVaani converts noisy, code-switched Indian speech (Hinglish, Tanglish, Hindi, Tamil, English) into verified multi-step business actions across Inventory, Khata/Ledger, and GST Billing using the **Gemini Live API** on Google Cloud.

## Quick Start (Local)

1. Configure `.env` (optional for local demo mode, required for live cloud Gemini audio-to-audio):
   ```bash
   cp .env.example .env
   # Add GEMINI_API_KEY=... OR set USE_VERTEX_AI=true + GOOGLE_CLOUD_PROJECT=...
   ```

2. Start the backend (serves the pre-built React UI on port `8080`):
   ```bash
   cd backend
   .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
   ```
   Open `http://localhost:8080`.

3. Optional frontend hot-reload dev server:
   ```bash
   cd frontend && npm run dev
   ```

## Run Tests
```bash
cd backend
.venv/bin/pytest -v
```

## Deploy to Google Cloud Run (with $100 GCP Credits)
```bash
export PROJECT_ID="your-gcp-project-id"
export REGION="us-central1"
chmod +x deploy_cloud_run.sh
./deploy_cloud_run.sh
```
