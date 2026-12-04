from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class OrderItemInput(BaseModel):
    sku_query: str
    qty: int = Field(ge=1)
    unit: Optional[str] = None


class ScenarioRunRequest(BaseModel):
    utterance: str
    language_hint: str = "hinglish"
    noise_db: int = 75
    acoustic_confidence: float = Field(default=0.91, ge=0.0, le=1.0)
    barge_in_correction: Optional[str] = None
    session_id: Optional[str] = None


class HitlResolveRequest(BaseModel):
    decision: Literal["APPROVE", "HOLD"]
    approver_name: str = "Rajesh Gupta (Owner)"
    note: str = ""


class VoiceTurnInput(BaseModel):
    text: str
    language_hint: str = "hinglish"
    noise_db: int = 72
    acoustic_confidence: float = Field(default=0.92, ge=0.0, le=1.0)
    session_id: str = "default"
    barge_in: bool = False


class ActionTraceItem(BaseModel):
    id: str
    tx_id: str
    step_order: int
    tool_name: str
    status: str
    latency_ms: int
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: str
