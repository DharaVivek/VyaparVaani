import base64
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT_DIR, settings
from .db import init_and_seed_db
from .gemini_live import VoiceSessionManager
from .models import HitlResolveRequest, ScenarioRunRequest
from .parser import parse_msme_utterance
from .tools import (
    commit_transaction,
    execute_order_workflow,
    generate_eod_digest,
    get_dashboard_snapshot,
    resolve_hitl,
    undo_transaction,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_and_seed_db()
    yield


app = FastAPI(
    title="VyaparVaani — Voice-to-Action MSME Ops Copilot",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "mode": "gemini_live" if settings.live_mode_configured else "simulator_ready",
        "model": settings.gemini_live_model,
        "use_vertex_ai": settings.use_vertex_ai,
    }


@app.get("/api/dashboard")
def dashboard():
    return get_dashboard_snapshot()


@app.get("/api/digest/eod")
def eod_digest():
    return generate_eod_digest()


@app.post("/api/demo/reset")
def reset_demo():
    init_and_seed_db(force_reset=True)
    return {"status": "reset_ok", "dashboard": get_dashboard_snapshot()}


@app.post("/api/scenarios/run")
def run_scenario(req: ScenarioRunRequest):
    combined = req.utterance
    if req.barge_in_correction:
        combined = f"{req.utterance} ... {req.barge_in_correction}"
    parsed = parse_msme_utterance(combined, language_hint=req.language_hint)
    if not parsed["customer_query"] or not parsed["items"]:
        raise HTTPException(status_code=400, detail="Could not parse customer or items from utterance")

    ttfa = max(310, min(480, 355 + int((req.noise_db - 60) * 1.5)))
    result = execute_order_workflow(
        customer_query=parsed["customer_query"],
        raw_items=parsed["items"],
        upi_received=parsed["upi_received"],
        language=parsed["language"],
        noise_db=req.noise_db,
        acoustic_confidence=req.acoustic_confidence,
        spoken_input=req.utterance,
        corrected_input=parsed["corrected_input"] or req.barge_in_correction,
        session_id=req.session_id or "demo-scenario",
        ttfa_ms=ttfa,
    )
    return {"result": result, "dashboard": get_dashboard_snapshot()}


@app.post("/api/transactions/{tx_id}/confirm")
def confirm_tx(tx_id: str):
    try:
        tx = commit_transaction(tx_id)
        return {"transaction": tx, "dashboard": get_dashboard_snapshot()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/transactions/{tx_id}/undo")
def undo_tx(tx_id: str):
    try:
        tx = undo_transaction(tx_id)
        return {"transaction": tx, "dashboard": get_dashboard_snapshot()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/hitl/{tx_id}/resolve")
def hitl_resolve(tx_id: str, req: HitlResolveRequest):
    try:
        tx = resolve_hitl(
            tx_id=tx_id,
            decision=req.decision,
            approver_name=req.approver_name,
            note=req.note,
        )
        return {"transaction": tx, "dashboard": get_dashboard_snapshot()}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.websocket("/ws/voice/{session_id}")
async def voice_ws(websocket: WebSocket, session_id: str):
    await websocket.accept()

    async def emit(payload: dict):
        await websocket.send_text(json.dumps(payload))

    manager = VoiceSessionManager(session_id=session_id, emit=emit)
    await manager.start()

    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "audio_chunk":
                pcm_bytes = base64.b64decode(msg["data"])
                await manager.send_audio_pcm(
                    pcm_bytes,
                    noise_db=int(msg.get("noise_db", 74)),
                    confidence=float(msg.get("acoustic_confidence", 0.92)),
                )
            elif mtype == "text_turn":
                await manager.handle_text_or_bargein(
                    text=msg.get("text", ""),
                    language_hint=msg.get("language", "hinglish"),
                    noise_db=int(msg.get("noise_db", 74)),
                    acoustic_confidence=float(msg.get("acoustic_confidence", 0.91)),
                    barge_in=bool(msg.get("barge_in", False)),
                )
            elif mtype == "barge_in":
                await emit({"type": "interrupted", "reason": "User tapped barge-in interrupt"})
    except WebSocketDisconnect:
        await manager.stop()
    except Exception:
        await manager.stop()


# Serve built React frontend in production (Cloud Run single-container deployment)
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
