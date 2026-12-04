# VyaparVaani — Implementation Plan & Status

**Team:** Agent Zero • **Team Leader:** Dhara Vivek Samineni  
**Project:** Real-Time Voice-to-Action Agentic Ops Copilot for Indian MSMEs (Build with Google Gemini)

---

## 1. What Is Done ✅

### A. Core Backend & Agentic Workflow (`backend/`)
- **FastAPI + WebSocket Voice Gateway (`backend/app/main.py`, `backend/app/gemini_live.py`)**:
  - Dual-mode `VoiceSessionManager` supporting **Gemini Live API** (`google-genai` bidirectional 16kHz/24kHz native audio-to-audio, input/output transcription, `interrupted`, `tool_call_cancellation`, `send_tool_response`) and a zero-key **Local Demo Agent** fallback.
- **Business Logic & Multi-Step Tool Orchestration (`backend/app/tools.py`, `backend/app/parser.py`)**:
  - Customer & regional SKU alias resolution (`peela tel` → Fortune Mustard Oil, `godhumai maavu` → Aashirvaad Atta, `cheeni`/`sarkarai` → Madhur Sugar).
  - Mid-sentence barge-in correction parsing (`"12... ruko 8 peti"` → `8`).
  - Parallel pre-commit guardrails: godown stock check + alternate SKU suggestion, 2-hour duplicate order check, acoustic confidence gate (`< 0.78`), and credit-limit policy gate.
  - **Human-in-the-Loop (HITL)** queue (`AWAITING_HITL`) with 1-tap Owner **Approve Once** / **Hold Order**.
  - **Transaction Safety**: Spoken read-back confirmation script (Hinglish / Tanglish / English), atomic inventory deduction + double-entry Khata ledger update, and a **60-second Voice Undo** window.
  - **Workflow Visibility & Bonus Outputs**: Per-step `action_traces` with latency (`ms`), regional WhatsApp GST invoice generator, and bilingual English/Hindi Owner EOD digest.
- **Database (`backend/app/db.py`)**:
  - SQLite schema seeded with 4 Indian MSME wholesale customers, 7 SKUs with regional aliases, and opening ledger entries.
- **Automated Tests (`backend/tests/test_workflow.py`)**:
  - 4/4 `pytest` tests passing covering Hinglish barge-in + HITL approval, Tanglish straight-through + 60s Undo, 82 dB low-confidence & stockout exceptions, and WebSocket live turn + interrupt.

### B. Frontend UI (`frontend/`)
- **React + TypeScript + Tailwind CSS (`frontend/src/App.tsx`, `frontend/src/audio.ts`)**:
  - **Tab 1 — Field Voice Console**: Live mic PCM streaming, Barge-In interrupt button, language selector, simulated 75 dB mandi background noise toggle, live dialogue & read-back, Confirm / 60s Undo buttons, and 4 one-click demo scenarios.
  - **Tab 2 — Owner HITL & Workflow Trace**: Live KPIs (`TTFA ms`, automation %, AI cost vs manual baseline), HITL approval queue, live step-by-step action audit trail, and bilingual EOD digest.
  - **Tab 3 — Inventory, Khata Ledger & ROI**: Live stock & reservations table, credit utilization bars, double-entry ledger log, and interactive unit economics calculator (`₹0.67/tx` vs `₹22/tx`).

### C. Deployment & Automated Demo Video Setup
- **Cloud Run Packaging**: `Dockerfile` (multi-stage Node + Python build), `deploy_cloud_run.sh`, `.env.example`, and `.gitignore`.
- **Automated AI Demo Video Generator (`demo_generator/`)**:
  - `storyboard.py`, `generate_voiceover.py` (Gemini Live native audio → `edge-tts` → macOS `say` + 75 dB mandi noise mixing), `record_demo.py` (Playwright Chrome UI agent), and `build_demo_video.py` (`ffmpeg` muxer).

---

## 2. Next Steps 🚀

### Immediate (Required for Final Hackathon Submission)
1. **Configure Gemini / Google Cloud Credentials in `.env`**:
   - For Vertex AI (\$100 GCP credits): set `USE_VERTEX_AI=true`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION=us-central1`, and `GEMINI_LIVE_MODEL=gemini-live-2.5-flash-native-audio`.
   - Or for Google AI Studio: set `GEMINI_API_KEY=...` and `USE_VERTEX_AI=false`.
2. **Create & Push Public GitHub Repository**:
   - Create a public GitHub repo (e.g. `VyaparVaani`), add the `origin` remote, and push `main`.
3. **Deploy Working Prototype to Google Cloud Run**:
   - Install `gcloud` CLI (`brew install --cask google-cloud-sdk`), run `gcloud auth login`, and execute `./deploy_cloud_run.sh` to get the public `https://vyaparvaani-....a.run.app` URL.
4. **Generate & Upload Demo Video**:
   - Run `cd demo_generator && .venv/bin/python build_demo_video.py` (optionally with `DEMO_APP_URL` set to the Cloud Run URL) to produce `demo_generator/output/VyaparVaani_Demo_Final.mp4`, then upload to YouTube/Google Drive.
5. **Submit on Hackathon Portal**:
   - Paste Prototype Brief, Cloud Run URL, GitHub Repo URL, Demo Video URL, Build Journey social post links, and upload `Agent_Zero_VyaparVaani_Submission.pdf`.

### Post-Hackathon Production Hardening
- Migrate SQLite (`vyaparvaani.db`) to managed **Cloud SQL (PostgreSQL)** via `DATABASE_URL` and **Firestore** for distributed 60s Undo & WebSocket session state.
- Connect live **WhatsApp Business Cloud API** tokens (`WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`) and **TallyPrime / Zoho Books** webhooks.
- Export OpenTelemetry traces directly to **Google Cloud Trace** and add customer-specific voice biometrics / PIN verification for high-value credit overrides.
