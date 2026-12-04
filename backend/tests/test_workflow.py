import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.db import init_and_seed_db
from app.main import app


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    db_file = tmp_path / "test_vyaparvaani.db"
    settings.database_url = f"sqlite:///{db_file}"
    settings.gemini_api_key = ""
    settings.use_vertex_ai = False
    init_and_seed_db(force_reset=True)
    yield


def test_hinglish_bargein_and_hitl_approval():
    client = TestClient(app)

    # 1. Run Hinglish order with mid-sentence barge-in correction (12 -> 8 peti)
    resp = client.post(
        "/api/scenarios/run",
        json={
            "utterance": "Sharma Kirana ko 12... ruko 8 peti Fortune oil aur 5 bora atta bhejo, ₹4,000 UPI jama karo",
            "language_hint": "hinglish",
            "noise_db": 76,
            "acoustic_confidence": 0.91,
        },
    )
    assert resp.status_code == 200
    result = resp.json()["result"]
    assert result["status"] == "AWAITING_HITL"
    assert result["items"][0]["qty"] == 8  # Corrected from 12 -> 8
    assert result["upi_received"] == 4000.0
    assert result["policy_reason"] is not None
    tx_id = result["tx_id"]

    # 2. Owner approves HITL override
    hitl_resp = client.post(
        f"/api/hitl/{tx_id}/resolve",
        json={"decision": "APPROVE", "approver_name": "Rajesh Gupta"},
    )
    assert hitl_resp.status_code == 200
    tx = hitl_resp.json()["transaction"]
    assert tx["status"] == "COMMITTED"
    assert tx["whatsapp_message"] is not None
    assert "Sharma Kirana" in tx["whatsapp_message"]


def test_tanglish_straight_through_and_undo():
    client = TestClient(app)

    resp = client.post(
        "/api/scenarios/run",
        json={
            "utterance": "Lakshmi Stores-ku 4 bag basmati rice, 3 bora atta anuppunga, ₹5,000 UPI vanthuruchu",
            "language_hint": "tanglish",
            "noise_db": 72,
            "acoustic_confidence": 0.94,
        },
    )
    assert resp.status_code == 200
    result = resp.json()["result"]
    assert result["status"] == "PENDING_CONFIRMATION"
    assert result["language"] == "tanglish"
    tx_id = result["tx_id"]

    # Confirm spoken read-back
    conf = client.post(f"/api/transactions/{tx_id}/confirm")
    assert conf.status_code == 200
    committed = conf.json()["transaction"]
    assert committed["status"] == "COMMITTED"
    assert "Vanakkam" in committed["whatsapp_message"]

    # Undo within 60-second safety window
    undo = client.post(f"/api/transactions/{tx_id}/undo")
    assert undo.status_code == 200
    undone = undo.json()["transaction"]
    assert undone["status"] == "UNDONE"
    assert undone["customer_balance"] == 12500.0  # Restored cleanly


def test_low_confidence_and_stockout_exceptions():
    client = TestClient(app)

    # Low acoustic confidence due to 82 dB horn noise
    r1 = client.post(
        "/api/scenarios/run",
        json={
            "utterance": "Patel Provision ko 4 bora cheeni bhejo",
            "language_hint": "hinglish",
            "noise_db": 82,
            "acoustic_confidence": 0.64,
        },
    )
    assert r1.status_code == 200
    assert r1.json()["result"]["status"] == "CLARIFICATION_NEEDED"
    assert "82 dB" in r1.json()["result"]["clarification_question"]

    # Stockout check (only 4 bora Madhur Sugar in stock)
    r2 = client.post(
        "/api/scenarios/run",
        json={
            "utterance": "Annapurna Mart ko 10 bora madhur sugar bhejo",
            "language_hint": "hinglish",
            "noise_db": 70,
            "acoustic_confidence": 0.93,
        },
    )
    assert r2.status_code == 200
    assert r2.json()["result"]["status"] == "CLARIFICATION_NEEDED"
    assert "sirf 4 bora" in r2.json()["result"]["clarification_question"]


def test_websocket_voice_turn_and_bargein():
    client = TestClient(app)
    with client.websocket_connect("/ws/voice/test-ws") as ws:
        ready = ws.receive_json()
        assert ready["type"] == "session_ready"

        ws.send_json(
            {
                "type": "text_turn",
                "text": "Lakshmi Stores-ku 2 bag basmati rice anuppunga, 2000 UPI vanthuruchu",
                "language": "tanglish",
                "noise_db": 71,
                "acoustic_confidence": 0.93,
                "barge_in": True,
            }
        )
        events = []
        for _ in range(4):
            ev = ws.receive_json()
            events.append(ev)
            if ev["type"] == "agent_turn":
                break
        types_seen = [e["type"] for e in events]
        assert "interrupted" in types_seen
        assert "agent_turn" in types_seen
        agent_ev = [e for e in events if e["type"] == "agent_turn"][0]
        assert agent_ev["transaction"]["status"] == "PENDING_CONFIRMATION"
