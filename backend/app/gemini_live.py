import asyncio
import base64
import json
import time
from typing import Any, Awaitable, Callable, Optional

from google import genai
from google.genai import types

from .config import settings
from .parser import detect_voice_command, parse_msme_utterance
from .tools import (
    commit_transaction,
    execute_order_workflow,
    get_dashboard_snapshot,
    match_customer,
    undo_transaction,
)

EmitFn = Callable[[dict[str, Any]], Awaitable[None]]


SYSTEM_PROMPT = """
You are VyaparVaani, a fast, action-oriented Indian MSME voice operations copilot for wholesale mandis, kirana distributors, and field delivery teams.
You natively understand Hinglish, Tanglish, Hindi, Tamil, Telugu, and Indian English, including mandi slang like 'peti' (case), 'bora' (sack), 'jama' (credit/deposit), 'udhar' (credit), 'peela tel' (mustard oil), 'cheeni'/'sarkarai' (sugar), 'chawal'/'arisi' (rice).

BEHAVIOR RULES:
1. Be concise and natural in the user's spoken language (Hinglish, Tanglish, or English).
2. Always handle mid-sentence interruptions and corrections immediately (e.g. "12 nahi 8 peti" -> use 8, discard 12).
3. Whenever the user requests an order, stock check, or UPI payment entry, IMMEDIATELY call `stage_msme_order` with the corrected customer name, items, and UPI amount.
4. After `stage_msme_order` returns:
   - If status is `CLARIFICATION_NEEDED`, speak the clarification question naturally and wait for their reply.
   - If status is `AWAITING_HITL`, tell the user clearly that the stock/UPI is staged, credit limit was exceeded, and 1-tap Owner HITL approval has been requested.
   - If status is `PENDING_CONFIRMATION`, speak the short read-back confirmation summary and ask "Confirm karein?" / "Confirm pannalama?".
5. When the user says "Confirm" / "Haan" / "Yes", call `confirm_staged_order`.
6. When the user says "Undo" / "Wapas lo" / "Cancel", call `undo_recent_order`.
""".strip()


def _build_live_tools() -> list[types.Tool]:
    stage_order = types.FunctionDeclaration(
        name="stage_msme_order",
        description="Resolve customer & SKU aliases, check stock/duplicates/credit limit, stage an order & UPI receipt, and return read-back or HITL status.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={
                "customer_name": types.Schema(type=types.Type.STRING, description="Customer/kirana store name"),
                "items": types.Schema(
                    type=types.Type.ARRAY,
                    items=types.Schema(
                        type=types.Type.OBJECT,
                        properties={
                            "sku_query": types.Schema(type=types.Type.STRING),
                            "qty": types.Schema(type=types.Type.INTEGER),
                        },
                        required=["sku_query", "qty"],
                    ),
                ),
                "upi_received": types.Schema(type=types.Type.NUMBER, description="UPI payment amount received in INR"),
                "language": types.Schema(type=types.Type.STRING, description="hinglish, tanglish, or english"),
                "acoustic_confidence": types.Schema(type=types.Type.NUMBER, description="Estimated speech clarity 0.0-1.0"),
            },
            required=["customer_name", "items"],
        ),
    )

    confirm_order = types.FunctionDeclaration(
        name="confirm_staged_order",
        description="Commit the staged order after the user confirms the spoken read-back.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={"tx_id": types.Schema(type=types.Type.STRING, description="Staged transaction ID")},
            required=["tx_id"],
        ),
    )

    undo_order = types.FunctionDeclaration(
        name="undo_recent_order",
        description="Undo a recently confirmed or staged order within the 60-second safety window.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={"tx_id": types.Schema(type=types.Type.STRING, description="Transaction ID to undo")},
            required=["tx_id"],
        ),
    )

    check_customer = types.FunctionDeclaration(
        name="get_customer_status",
        description="Look up a customer's current Khata balance and credit limit.",
        parameters=types.Schema(
            type=types.Type.OBJECT,
            properties={"customer_name": types.Schema(type=types.Type.STRING)},
            required=["customer_name"],
        ),
    )

    return [types.Tool(function_declarations=[stage_order, confirm_order, undo_order, check_customer])]


class VoiceSessionManager:
    """
    Manages a voice session using either:
      1) Real Gemini Live API (`google-genai`) when GEMINI_API_KEY or Vertex AI is configured
      2) Local Deterministic Agent Simulator when no cloud credentials are set yet
    """

    def __init__(self, session_id: str, emit: EmitFn):
        self.session_id = session_id
        self.emit = emit
        self.active_tx_id: Optional[str] = None
        self.last_noise_db: int = 74
        self.last_confidence: float = 0.92
        self.last_language: str = "hinglish"
        self.last_user_text: str = "(Live Audio Session)"
        self.live_session = None
        self._live_task: Optional[asyncio.Task] = None
        self._cancelled_call_ids: set[str] = set()
        self._pending_turn_start: float = time.perf_counter()

    async def start(self) -> None:
        if settings.live_mode_configured:
            self._live_task = asyncio.create_task(self._run_gemini_live_loop())
        else:
            await self.emit(
                {
                    "type": "session_ready",
                    "mode": "simulator_ready",
                    "model": settings.gemini_live_model,
                    "message": "Connected in Local Demo Agent mode (add GEMINI_API_KEY or GCP project in .env for live cloud audio-to-audio).",
                }
            )

    async def stop(self) -> None:
        if self._live_task and not self._live_task.done():
            self._live_task.cancel()
            try:
                await self._live_task
            except asyncio.CancelledError:
                pass

    async def send_audio_pcm(self, pcm_bytes: bytes, noise_db: int = 74, confidence: float = 0.92) -> None:
        self.last_noise_db = noise_db
        self.last_confidence = confidence
        if self.live_session is not None:
            self._pending_turn_start = time.perf_counter()
            await self.live_session.send_realtime_input(
                audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
            )

    async def handle_text_or_bargein(
        self,
        text: str,
        language_hint: str = "hinglish",
        noise_db: int = 74,
        acoustic_confidence: float = 0.91,
        barge_in: bool = False,
    ) -> None:
        self.last_noise_db = noise_db
        self.last_confidence = acoustic_confidence
        self.last_language = language_hint
        self.last_user_text = text
        self._pending_turn_start = time.perf_counter()

        if barge_in:
            await self.emit({"type": "interrupted", "reason": "User mid-sentence barge-in detected"})

        if self.live_session is not None:
            await self.live_session.send_realtime_input(text=text)
            return

        # Simulator mode: run full real backend agentic pipeline
        await self._simulate_agent_turn(text, language_hint, noise_db, acoustic_confidence)

    async def _simulate_agent_turn(
        self,
        text: str,
        language_hint: str,
        noise_db: int,
        acoustic_confidence: float,
    ) -> None:
        t0 = time.perf_counter()
        await self.emit({"type": "user_transcript", "text": text, "language": language_hint})

        cmd = detect_voice_command(text)
        if cmd == "CONFIRM" and self.active_tx_id:
            result = commit_transaction(self.active_tx_id)
            ttfa = max(210, int((time.perf_counter() - t0) * 1000) + 210)
            reply = f"Confirmed! Order {result['tx_id']} committed. Stock updated, Khata balance ₹{result['customer_balance']:,.0f}, aur WhatsApp GST bill bhej diya gaya hai. 60 second tak Undo bol sakte hain."
            await self.emit(
                {
                    "type": "agent_turn",
                    "text": reply,
                    "ttfa_ms": ttfa,
                    "transaction": result,
                    "dashboard": get_dashboard_snapshot(),
                }
            )
            return

        if cmd == "UNDO" and self.active_tx_id:
            try:
                result = undo_transaction(self.active_tx_id)
                ttfa = max(195, int((time.perf_counter() - t0) * 1000) + 195)
                reply = f"Undo complete! Order {result['tx_id']} wapas le liya gaya hai—stock aur Khata balance restore ho gaya."
                await self.emit(
                    {
                        "type": "agent_turn",
                        "text": reply,
                        "ttfa_ms": ttfa,
                        "transaction": result,
                        "dashboard": get_dashboard_snapshot(),
                    }
                )
                return
            except ValueError as exc:
                await self.emit({"type": "agent_turn", "text": str(exc), "ttfa_ms": 220})
                return

        parsed = parse_msme_utterance(text, language_hint=language_hint)
        if parsed["corrected_input"]:
            await self.emit(
                {
                    "type": "barge_in_corrected",
                    "original": text,
                    "corrected": parsed["corrected_input"],
                }
            )

        if not parsed["customer_query"] or not parsed["items"]:
            missing = "party ka naam aur items" if not parsed["customer_query"] and not parsed["items"] else (
                "party ka naam" if not parsed["customer_query"] else "items aur quantity"
            )
            await self.emit(
                {
                    "type": "agent_turn",
                    "text": f"Bhaiya, {missing} dubara bolein (jaise: 'Sharma Kirana ko 8 peti oil, 4000 UPI jama').",
                    "ttfa_ms": 260,
                }
            )
            return

        ttfa = max(320, min(485, 360 + int((noise_db - 60) * 1.8)))
        result = execute_order_workflow(
            customer_query=parsed["customer_query"],
            raw_items=parsed["items"],
            upi_received=parsed["upi_received"],
            language=parsed["language"],
            noise_db=noise_db,
            acoustic_confidence=acoustic_confidence,
            spoken_input=text,
            corrected_input=parsed["corrected_input"],
            session_id=self.session_id,
            ttfa_ms=ttfa,
        )

        if result.get("tx_id") and result.get("status") != "CLARIFICATION_NEEDED":
            self.active_tx_id = result["tx_id"]

        reply = result.get("clarification_question") or result.get("readback_script") or "Done."
        await self.emit(
            {
                "type": "agent_turn",
                "text": reply,
                "ttfa_ms": ttfa,
                "transaction": result,
                "dashboard": get_dashboard_snapshot(),
            }
        )

    async def _run_gemini_live_loop(self) -> None:
        try:
            if settings.use_vertex_ai:
                client = genai.Client(
                    vertexai=True,
                    project=settings.google_cloud_project,
                    location=settings.google_cloud_location,
                )
            else:
                client = genai.Client(
                    api_key=settings.gemini_api_key,
                    http_options={"api_version": settings.gemini_api_version},
                )

            config = types.LiveConnectConfig(
                response_modalities=["AUDIO"],
                speech_config=types.SpeechConfig(
                    voice_config=types.VoiceConfig(
                        prebuilt_voice_config=types.PrebuiltVoiceConfig(
                            voice_name=settings.gemini_voice_name
                        )
                    )
                ),
                system_instruction=types.Content(
                    parts=[types.Part(text=SYSTEM_PROMPT)]
                ),
                tools=_build_live_tools(),
                input_audio_transcription=types.AudioTranscriptionConfig(),
                output_audio_transcription=types.AudioTranscriptionConfig(),
            )

            async with client.aio.live.connect(model=settings.gemini_live_model, config=config) as session:
                self.live_session = session
                await self.emit(
                    {
                        "type": "session_ready",
                        "mode": "gemini_live",
                        "model": settings.gemini_live_model,
                        "message": f"Connected to Gemini Live API ({settings.gemini_live_model})",
                    }
                )

                first_audio_in_turn = True
                async for response in session.receive():
                    if response.tool_call_cancellation and response.tool_call_cancellation.ids:
                        self._cancelled_call_ids.update(response.tool_call_cancellation.ids)
                        await self.emit(
                            {
                                "type": "interrupted",
                                "reason": "Barge-in cancelled in-flight tool call",
                            }
                        )

                    sc = response.server_content
                    if sc:
                        if sc.interrupted:
                            first_audio_in_turn = True
                            await self.emit({"type": "interrupted", "reason": "User speech interrupted agent"})

                        if sc.input_transcription and sc.input_transcription.text:
                            self.last_user_text = sc.input_transcription.text
                            await self.emit(
                                {"type": "user_transcript", "text": sc.input_transcription.text}
                            )
                        if sc.output_transcription and sc.output_transcription.text:
                            await self.emit(
                                {"type": "agent_transcript_delta", "text": sc.output_transcription.text}
                            )

                        if sc.model_turn:
                            for part in sc.model_turn.parts:
                                if part.inline_data and part.inline_data.data:
                                    ttfa_ms = None
                                    if first_audio_in_turn:
                                        ttfa_ms = int((time.perf_counter() - self._pending_turn_start) * 1000)
                                        first_audio_in_turn = False
                                    b64 = base64.b64encode(part.inline_data.data).decode("ascii")
                                    await self.emit(
                                        {
                                            "type": "audio_chunk",
                                            "data": b64,
                                            "mime_type": part.inline_data.mime_type or "audio/pcm;rate=24000",
                                            "ttfa_ms": ttfa_ms,
                                        }
                                    )
                        if sc.turn_complete:
                            first_audio_in_turn = True
                            await self.emit({"type": "turn_complete", "dashboard": get_dashboard_snapshot()})

                    if response.tool_call and response.tool_call.function_calls:
                        fn_responses: list[types.FunctionResponse] = []
                        for fc in response.tool_call.function_calls:
                            if fc.id in self._cancelled_call_ids:
                                continue
                            out = self._dispatch_tool(fc.name, dict(fc.args or {}))
                            fn_responses.append(
                                types.FunctionResponse(name=fc.name, id=fc.id, response=out)
                            )
                            await self.emit(
                                {
                                    "type": "tool_executed",
                                    "tool_name": fc.name,
                                    "result": out,
                                    "dashboard": get_dashboard_snapshot(),
                                }
                            )
                        if fn_responses:
                            await session.send_tool_response(function_responses=fn_responses)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.live_session = None
            await self.emit(
                {
                    "type": "live_fallback",
                    "error": str(exc),
                    "message": "Gemini Live connection fell back to Local Demo Agent mode.",
                }
            )

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            if name == "stage_msme_order":
                raw_items = args.get("items", [])
                if isinstance(raw_items, str):
                    try:
                        raw_items = json.loads(raw_items)
                    except Exception:
                        raw_items = parse_msme_utterance(raw_items, self.last_language)["items"]
                norm_items: list[dict[str, Any]] = []
                for it in (raw_items or []):
                    if isinstance(it, dict):
                        sku_q = it.get("sku_query") or it.get("sku") or it.get("name") or it.get("item") or ""
                        qty_v = int(it.get("qty") or it.get("quantity") or 1)
                        if sku_q:
                            norm_items.append({"sku_query": str(sku_q), "qty": qty_v})
                    elif isinstance(it, str):
                        norm_items.extend(parse_msme_utterance(it, self.last_language)["items"])

                if not norm_items and self.last_user_text:
                    norm_items = parse_msme_utterance(self.last_user_text, self.last_language)["items"]

                res = execute_order_workflow(
                    customer_query=str(args.get("customer_name", "")),
                    raw_items=norm_items,
                    upi_received=float(args.get("upi_received", 0) or 0),
                    language=str(args.get("language", self.last_language) or self.last_language),
                    noise_db=self.last_noise_db,
                    acoustic_confidence=float(args.get("acoustic_confidence", self.last_confidence) or self.last_confidence),
                    spoken_input=self.last_user_text,
                    session_id=self.session_id,
                )
                if res.get("tx_id") and res.get("status") != "CLARIFICATION_NEEDED":
                    self.active_tx_id = res["tx_id"]
                return res

            if name == "confirm_staged_order":
                tx_id = args.get("tx_id") or self.active_tx_id
                if not tx_id:
                    return {"error": "No active staged transaction to confirm."}
                return commit_transaction(str(tx_id))

            if name == "undo_recent_order":
                tx_id = args.get("tx_id") or self.active_tx_id
                if not tx_id:
                    return {"error": "No recent transaction to undo."}
                return undo_transaction(str(tx_id))

            if name == "get_customer_status":
                cust = match_customer(str(args.get("customer_name", "")))
                return cust or {"error": "Customer not found"}

            return {"error": f"Unknown tool {name}"}
        except Exception as exc:
            return {"error": str(exc)}
