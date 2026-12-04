import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Database,
  FileText,
  IndianRupee,
  Mic,
  MicOff,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  Undo2,
  Volume2,
  VolumeX,
  XCircle,
} from "lucide-react";
import { audioEngine } from "./audio";
import type { ChatTurn, DashboardSnapshot, Transaction } from "./types";

type TabId = "voice" | "owner" | "ledger";

const DEMO_SCENARIOS = [
  {
    id: "hinglish-bargein-hitl",
    label: "1. Hinglish + Barge-In + HITL Credit Breach",
    tag: "76 dB Mandi • Barge-In",
    language: "hinglish",
    noiseDb: 76,
    confidence: 0.91,
    utterance:
      "Sharma Kirana ko 12... ruko 8 peti Fortune oil aur 5 bora atta bhejo, ₹4,000 UPI jama karo",
  },
  {
    id: "tanglish-straight",
    label: "2. Tanglish + Straight-Through + Read-Back",
    tag: "72 dB Van • Auto-Commit",
    language: "tanglish",
    noiseDb: 72,
    confidence: 0.94,
    utterance:
      "Lakshmi Stores-ku 4 bag basmati rice, 3 bora atta anuppunga, ₹5,000 UPI vanthuruchu",
  },
  {
    id: "noisy-lowconf",
    label: "3. 82 dB Horn Noise (Low-Confidence Guard)",
    tag: "82 dB Traffic • Conf 0.64",
    language: "hinglish",
    noiseDb: 82,
    confidence: 0.64,
    utterance: "Patel Provision ko 4 bora cheeni bhejo",
  },
  {
    id: "stockout-alt",
    label: "4. Stockout Exception & Alternate SKU",
    tag: "74 dB • Stock Guard",
    language: "hinglish",
    noiseDb: 74,
    confidence: 0.92,
    utterance: "Annapurna Mart ko 10 bora madhur sugar bhejo",
  },
];

function statusBadge(status: string) {
  switch (status) {
    case "COMMITTED":
    case "OK":
    case "APPROVED":
    case "SENT_PREVIEW":
      return "bg-emerald-100 text-emerald-800 border-emerald-200";
    case "AWAITING_HITL":
    case "PENDING":
      return "bg-amber-100 text-amber-800 border-amber-300";
    case "PENDING_CONFIRMATION":
      return "bg-blue-100 text-blue-800 border-blue-200";
    case "CLARIFICATION_NEEDED":
    case "STOCK_EXCEPTION":
    case "DUPLICATE_DETECTED":
      return "bg-rose-100 text-rose-800 border-rose-200";
    case "UNDONE":
    case "HELD":
    case "HELD_BY_OWNER":
      return "bg-slate-200 text-slate-700 border-slate-300";
    default:
      return "bg-slate-100 text-slate-700 border-slate-200";
  }
}

export default function App() {
  const [tab, setTab] = useState<TabId>("voice");
  const [dashboard, setDashboard] = useState<DashboardSnapshot | null>(null);
  const [activeTx, setActiveTx] = useState<Transaction | null>(null);
  const [turns, setTurns] = useState<ChatTurn[]>([
    {
      id: "welcome",
      role: "system",
      text: "VyaparVaani ready. Speak in Hinglish/Tanglish, test mid-sentence barge-in corrections, or run a live field scenario below.",
      timestamp: new Date().toLocaleTimeString(),
    },
  ]);

  const [inputText, setInputText] = useState("");
  const [language, setLanguage] = useState("hinglish");
  const [noiseDb, setNoiseDb] = useState(76);
  const [confidence, setConfidence] = useState(0.91);
  const [playAmbientNoise, setPlayAmbientNoise] = useState(false);
  const [voiceFeedback, setVoiceFeedback] = useState(true);
  const [micActive, setMicActive] = useState(false);
  const [wsConnected, setWsConnected] = useState(false);
  const [lastTtfaMs, setLastTtfaMs] = useState(410);
  const [busy, setBusy] = useState(false);
  const [mutating, setMutating] = useState(false);
  const [undoSecondsLeft, setUndoSecondsLeft] = useState(0);
  const [msmeScaleCount, setMsmeScaleCount] = useState(100);

  const wsRef = useRef<WebSocket | null>(null);
  const recognitionRef = useRef<any>(null);
  const sessionId = useMemo(() => `sess-${Math.random().toString(36).slice(2, 8)}`, []);

  const refreshDashboard = useCallback(async () => {
    const res = await fetch("/api/dashboard");
    if (res.ok) {
      const data: DashboardSnapshot = await res.json();
      setDashboard(data);
    }
  }, []);

  useEffect(() => {
    void refreshDashboard();
  }, [refreshDashboard]);

  // Undo countdown timer
  useEffect(() => {
    if (!activeTx?.undo_expires_at || activeTx.status !== "COMMITTED") {
      setUndoSecondsLeft(0);
      return;
    }
    const update = () => {
      const diff = Math.max(
        0,
        Math.ceil((new Date(activeTx.undo_expires_at!).getTime() - Date.now()) / 1000)
      );
      setUndoSecondsLeft(diff);
    };
    update();
    const timer = setInterval(update, 500);
    return () => clearInterval(timer);
  }, [activeTx?.undo_expires_at, activeTx?.status]);

  // WebSocket setup
  useEffect(() => {
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/voice/${sessionId}`);
    wsRef.current = ws;

    ws.onopen = () => setWsConnected(true);
    ws.onclose = () => setWsConnected(false);
    ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "audio_chunk" && msg.data) {
        if (msg.ttfa_ms) setLastTtfaMs(msg.ttfa_ms);
        audioEngine.playPcm24kBase64(msg.data);
      } else if (msg.type === "interrupted") {
        audioEngine.stopAllPlayback();
        setTurns((prev) => [
          ...prev,
          {
            id: `int-${Date.now()}`,
            role: "system",
            text: `⚡ Barge-in interrupt: ${msg.reason}`,
            timestamp: new Date().toLocaleTimeString(),
          },
        ]);
      } else if (msg.type === "barge_in_corrected") {
        setTurns((prev) => [
          ...prev,
          {
            id: `corr-${Date.now()}`,
            role: "system",
            text: `Mid-sentence correction applied → "${msg.corrected}"`,
            timestamp: new Date().toLocaleTimeString(),
          },
        ]);
      } else if (msg.type === "agent_turn") {
        if (msg.ttfa_ms) setLastTtfaMs(msg.ttfa_ms);
        if (msg.transaction) setActiveTx(msg.transaction);
        if (msg.dashboard) setDashboard(msg.dashboard);
        setTurns((prev) => [
          ...prev,
          {
            id: `ag-${Date.now()}`,
            role: "agent",
            text: msg.text,
            ttfaMs: msg.ttfa_ms,
            tx: msg.transaction,
            timestamp: new Date().toLocaleTimeString(),
          },
        ]);
        if (voiceFeedback && msg.text) {
          audioEngine.speakText(msg.text, msg.transaction?.language || language);
        }
        setBusy(false);
      } else if (msg.type === "agent_transcript_delta" && msg.text) {
        setTurns((prev) => {
          const last = prev[prev.length - 1];
          if (last && last.id.startsWith("ag-stream-")) {
            return [
              ...prev.slice(0, -1),
              { ...last, text: last.text + msg.text, ttfaMs: lastTtfaMs },
            ];
          }
          return [
            ...prev,
            {
              id: `ag-stream-${Date.now()}`,
              role: "agent",
              text: msg.text,
              ttfaMs: lastTtfaMs,
              timestamp: new Date().toLocaleTimeString(),
            },
          ];
        });
      } else if (msg.type === "tool_executed" && msg.result) {
        if (msg.result.tx_id) setActiveTx(msg.result);
        if (msg.dashboard) setDashboard(msg.dashboard);
      } else if (msg.type === "turn_complete") {
        if (msg.dashboard) setDashboard(msg.dashboard);
        setTurns((prev) =>
          prev.map((t) =>
            t.id.startsWith("ag-stream-") ? { ...t, id: t.id.replace("ag-stream-", "ag-") } : t
          )
        );
        setBusy(false);
      } else if (msg.type === "user_transcript" && msg.text) {
        setTurns((prev) => {
          const last = prev[prev.length - 1];
          if (last && last.role === "user" && last.text === msg.text) return prev;
          return [
            ...prev,
            {
              id: `usr-${Date.now()}`,
              role: "user",
              text: msg.text,
              timestamp: new Date().toLocaleTimeString(),
            },
          ];
        });
      }
    };

    return () => {
      ws.close();
      audioEngine.stopMicStream();
      audioEngine.toggleMandiNoise(false);
    };
  }, [sessionId]);

  const sendTextTurn = (text: string, opts?: { lang?: string; noise?: number; conf?: number; bargeIn?: boolean }) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setBusy(true);
    audioEngine.stopAllPlayback();

    const uLang = opts?.lang ?? language;
    const uNoise = opts?.noise ?? noiseDb;
    const uConf = opts?.conf ?? confidence;

    setTurns((prev) => [
      ...prev,
      {
        id: `u-${Date.now()}`,
        role: "user",
        text: trimmed,
        timestamp: new Date().toLocaleTimeString(),
      },
    ]);

    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "text_turn",
          text: trimmed,
          language: uLang,
          noise_db: uNoise,
          acoustic_confidence: uConf,
          barge_in: opts?.bargeIn ?? false,
        })
      );
    } else {
      void fetch("/api/scenarios/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          utterance: trimmed,
          language_hint: uLang,
          noise_db: uNoise,
          acoustic_confidence: uConf,
          session_id: sessionId,
        }),
      })
        .then((r) => r.json())
        .then((data) => {
          if (data.result) {
            setActiveTx(data.result);
            const msg = data.result.clarification_question || data.result.readback_script;
            setTurns((prev) => [
              ...prev,
              {
                id: `ag-${Date.now()}`,
                role: "agent",
                text: msg,
                ttfaMs: data.result.ttfa_ms || 395,
                tx: data.result,
                timestamp: new Date().toLocaleTimeString(),
              },
            ]);
            if (voiceFeedback && msg) audioEngine.speakText(msg, uLang);
          }
          if (data.dashboard) setDashboard(data.dashboard);
        })
        .finally(() => setBusy(false));
    }
  };

  const toggleMic = async () => {
    if (micActive) {
      audioEngine.stopMicStream();
      if (recognitionRef.current) {
        try {
          recognitionRef.current.stop();
        } catch {
          // ignore
        }
      }
      setMicActive(false);
      return;
    }

    audioEngine.stopAllPlayback();
    setMicActive(true);

    try {
      await audioEngine.startMicStream((b64) => {
        if (
          dashboard?.mode === "gemini_live" &&
          wsRef.current &&
          wsRef.current.readyState === WebSocket.OPEN
        ) {
          wsRef.current.send(
            JSON.stringify({
              type: "audio_chunk",
              data: b64,
              noise_db: noiseDb,
              acoustic_confidence: confidence,
            })
          );
        }
      });
    } catch {
      // Mic permission denied or unavailable; still allow Web Speech or typed turn
    }

    // In local simulator mode, also attach Web Speech API if supported by browser
    if (dashboard?.mode !== "gemini_live") {
      const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
      if (SR) {
        const rec = new SR();
        rec.lang = language === "tanglish" ? "en-IN" : "hi-IN";
        rec.interimResults = false;
        rec.onresult = (e: any) => {
          const transcript = e.results?.[0]?.[0]?.transcript;
          if (transcript) {
            sendTextTurn(transcript, { bargeIn: true });
          }
        };
        rec.onerror = () => setMicActive(false);
        rec.onend = () => setMicActive(false);
        recognitionRef.current = rec;
        rec.start();
      }
    }
  };

  const handleBargeIn = () => {
    audioEngine.stopAllPlayback();
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "barge_in" }));
    }
    setInputText("Sharma Kirana ko 12... ruko 8 peti Fortune oil aur 5 bora atta bhejo, ₹4,000 UPI jama karo");
  };

  const confirmActiveTx = async () => {
    if (!activeTx || mutating) return;
    setMutating(true);
    try {
      const res = await fetch(`/api/transactions/${activeTx.tx_id}/confirm`, { method: "POST" });
      if (res.ok) {
        const data = await res.json();
        setActiveTx(data.transaction);
        setDashboard(data.dashboard);
        const msg = `Confirmed! ${data.transaction.tx_id} committed. WhatsApp GST bill ready.`;
        setTurns((prev) => [
          ...prev,
          { id: `c-${Date.now()}`, role: "agent", text: msg, ttfaMs: 240, tx: data.transaction, timestamp: new Date().toLocaleTimeString() },
        ]);
        if (voiceFeedback) audioEngine.speakText(msg, data.transaction.language);
      }
    } finally {
      setMutating(false);
    }
  };

  const undoActiveTx = async () => {
    if (!activeTx || mutating) return;
    setMutating(true);
    try {
      const res = await fetch(`/api/transactions/${activeTx.tx_id}/undo`, { method: "POST" });
      if (res.ok) {
        const data = await res.json();
        setActiveTx(data.transaction);
        setDashboard(data.dashboard);
        const msg = `Undo successful! ${data.transaction.tx_id} rolled back.`;
        setTurns((prev) => [
          ...prev,
          { id: `u-${Date.now()}`, role: "agent", text: msg, ttfaMs: 210, tx: data.transaction, timestamp: new Date().toLocaleTimeString() },
        ]);
        if (voiceFeedback) audioEngine.speakText(msg, data.transaction.language);
      }
    } finally {
      setMutating(false);
    }
  };

  const handleHitlDecision = async (txId: string, decision: "APPROVE" | "HOLD") => {
    if (mutating) return;
    setMutating(true);
    try {
      const res = await fetch(`/api/hitl/${txId}/resolve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          decision,
          approver_name: "Rajesh Gupta (Owner)",
          note: decision === "APPROVE" ? "Trusted mandi buyer; 7-day override OK" : "Hold until prior dues cleared",
        }),
      });
      if (res.ok) {
        const data = await res.json();
        setDashboard(data.dashboard);
        if (activeTx?.tx_id === txId) setActiveTx(data.transaction);
      }
    } finally {
      setMutating(false);
    }
  };

  const handleResetDemo = async () => {
    const res = await fetch("/api/demo/reset", { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      setDashboard(data.dashboard);
      setActiveTx(null);
      setTurns([
        {
          id: `rst-${Date.now()}`,
          role: "system",
          text: "Demo environment reset to fresh mandi seed state.",
          timestamp: new Date().toLocaleTimeString(),
        },
      ]);
    }
  };

  const pendingHitlCount = dashboard?.kpis.pending_hitl ?? 0;

  return (
    <div className="min-h-screen flex flex-col bg-slate-50">
      {/* Top Bar */}
      <header className="bg-slate-950 text-white border-b border-slate-800 sticky top-0 z-30">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-blue-500 to-teal-400 flex items-center justify-center font-black text-slate-950">
              V
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="font-bold text-lg tracking-tight">VyaparVaani</h1>
                <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-800 text-sky-300 border border-slate-700">
                  Team Agent Zero
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Real-Time Voice-to-Action Agentic Ops Copilot • Gemini Live API
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`text-xs font-semibold px-2.5 py-1 rounded-full border flex items-center gap-1.5 ${
                dashboard?.mode === "gemini_live"
                  ? "bg-emerald-950/80 text-emerald-300 border-emerald-700"
                  : "bg-indigo-950/80 text-indigo-200 border-indigo-700"
              }`}
            >
              <Sparkles className="w-3.5 h-3.5" />
              {dashboard?.mode === "gemini_live" ? "Gemini Live (Cloud)" : "Local Demo Agent"}
            </span>

            <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-900 border border-slate-700 text-emerald-300 flex items-center gap-1">
              <Activity className="w-3.5 h-3.5" />
              TTFA: {lastTtfaMs} ms
            </span>

            <span
              className={`text-xs px-2 py-1 rounded-full border ${
                wsConnected
                  ? "bg-slate-900 border-emerald-800 text-emerald-400"
                  : "bg-slate-900 border-amber-800 text-amber-300"
              }`}
            >
              {wsConnected ? "WS Live" : "REST Mode"}
            </span>

            <button
              onClick={handleResetDemo}
              className="text-xs font-semibold px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 flex items-center gap-1 transition"
            >
              <RotateCcw className="w-3.5 h-3.5" /> Reset
            </button>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="max-w-7xl mx-auto px-4 flex gap-2 border-t border-slate-800/80 pt-2">
          <button
            onClick={() => setTab("voice")}
            className={`px-4 py-2 text-sm font-semibold rounded-t-lg transition flex items-center gap-2 ${
              tab === "voice"
                ? "bg-slate-50 text-slate-950"
                : "text-slate-300 hover:text-white hover:bg-slate-900"
            }`}
          >
            <Mic className="w-4 h-4" /> Field Voice Console
          </button>
          <button
            onClick={() => setTab("owner")}
            className={`px-4 py-2 text-sm font-semibold rounded-t-lg transition flex items-center gap-2 ${
              tab === "owner"
                ? "bg-slate-50 text-slate-950"
                : "text-slate-300 hover:text-white hover:bg-slate-900"
            }`}
          >
            <ShieldAlert className="w-4 h-4" /> Owner HITL &amp; Workflow Trace
            {pendingHitlCount > 0 && (
              <span className="px-1.5 py-0.5 text-[11px] font-bold rounded-full bg-amber-500 text-slate-950">
                {pendingHitlCount}
              </span>
            )}
          </button>
          <button
            onClick={() => setTab("ledger")}
            className={`px-4 py-2 text-sm font-semibold rounded-t-lg transition flex items-center gap-2 ${
              tab === "ledger"
                ? "bg-slate-50 text-slate-950"
                : "text-slate-300 hover:text-white hover:bg-slate-900"
            }`}
          >
            <Database className="w-4 h-4" /> Inventory, Khata Ledger &amp; ROI
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl w-full mx-auto px-4 py-5 flex-1">
        {tab === "voice" && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            {/* Left: Voice Controls & Scenarios */}
            <div className="lg:col-span-5 space-y-4">
              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
                <div className="flex items-center justify-between mb-4">
                  <div>
                    <h2 className="font-bold text-slate-900">Mandi / Field Mic Console</h2>
                    <p className="text-xs text-slate-500">
                      Bidirectional voice + mid-sentence barge-in &amp; noise guard
                    </p>
                  </div>
                  <button
                    onClick={() => {
                      const next = !voiceFeedback;
                      setVoiceFeedback(next);
                      if (!next) audioEngine.stopAllPlayback();
                    }}
                    className="p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
                    title="Toggle spoken voice response"
                  >
                    {voiceFeedback ? <Volume2 className="w-4 h-4 text-blue-600" /> : <VolumeX className="w-4 h-4" />}
                  </button>
                </div>

                {/* Mic & Waveform */}
                <div className="bg-slate-950 rounded-xl p-4 text-center text-white mb-4">
                  <div className="flex items-center justify-center gap-1.5 h-10 mb-3">
                    {[12, 24, 34, 18, 30, 38, 22, 32, 16, 26].map((h, i) => (
                      <div
                        key={i}
                        style={{ height: `${h}px`, animationDelay: `${i * 70}ms` }}
                        className={`w-1.5 rounded-full ${
                          micActive || busy ? "bg-sky-400 animate-wave-bar" : "bg-slate-700"
                        }`}
                      />
                    ))}
                  </div>
                  <div className="flex items-center justify-center gap-3">
                    <button
                      onClick={toggleMic}
                      className={`px-5 py-2.5 rounded-xl font-bold text-sm flex items-center gap-2 transition ${
                        micActive
                          ? "bg-rose-600 hover:bg-rose-500 text-white"
                          : "bg-blue-600 hover:bg-blue-500 text-white"
                      }`}
                    >
                      {micActive ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
                      {micActive ? "Stop Mic" : "Speak Live"}
                    </button>
                    <button
                      onClick={handleBargeIn}
                      className="px-4 py-2.5 rounded-xl font-semibold text-sm bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 border border-amber-500/40 transition"
                    >
                      ⚡ Barge-In / Interrupt
                    </button>
                  </div>
                  <p className="text-[11px] text-slate-400 mt-2.5">
                    Acoustic Filter: {noiseDb} dB • Confidence Threshold: 0.78 • Lang: {language.toUpperCase()}
                  </p>
                </div>

                {/* Acoustic & Language Controls */}
                <div className="grid grid-cols-2 gap-3 mb-4">
                  <div>
                    <label className="text-xs font-semibold text-slate-600 block mb-1">
                      Language / Dialect
                    </label>
                    <select
                      value={language}
                      onChange={(e) => setLanguage(e.target.value)}
                      className="w-full rounded-lg border border-slate-300 px-2.5 py-1.5 text-sm bg-white"
                    >
                      <option value="hinglish">Hinglish (Hindi + EN)</option>
                      <option value="tanglish">Tanglish (Tamil + EN)</option>
                      <option value="english">Indian English</option>
                    </select>
                  </div>
                  <div>
                    <label className="text-xs font-semibold text-slate-600 block mb-1">
                      Mandi Noise: {noiseDb} dB
                    </label>
                    <div className="flex items-center gap-2">
                      <input
                        type="range"
                        min={45}
                        max={88}
                        value={noiseDb}
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          setNoiseDb(v);
                          setConfidence(v >= 80 ? 0.64 : 0.91);
                        }}
                        className="w-full"
                      />
                    </div>
                  </div>
                </div>

                <div className="flex items-center justify-between text-xs bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 mb-4">
                  <span className="font-medium text-slate-700">
                    Simulate 75 dB Mandi Background Noise
                  </span>
                  <button
                    onClick={() => {
                      const next = !playAmbientNoise;
                      setPlayAmbientNoise(next);
                      audioEngine.toggleMandiNoise(next);
                    }}
                    className={`px-2.5 py-1 rounded-md font-bold ${
                      playAmbientNoise ? "bg-amber-600 text-white" : "bg-slate-200 text-slate-700"
                    }`}
                  >
                    {playAmbientNoise ? "Noise ON" : "Noise OFF"}
                  </button>
                </div>

                {/* Text / Correction Input */}
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    sendTextTurn(inputText);
                    setInputText("");
                  }}
                  className="flex gap-2"
                >
                  <input
                    value={inputText}
                    onChange={(e) => setInputText(e.target.value)}
                    placeholder="Type or correct speech (e.g. 'Haan confirm karo' or 'Undo')..."
                    className="flex-1 rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                  />
                  <button
                    type="submit"
                    disabled={busy}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-semibold text-sm flex items-center gap-1.5 disabled:opacity-50"
                  >
                    <Send className="w-4 h-4" /> Send
                  </button>
                </form>
              </div>

              {/* 1-Click Judge Demo Scenarios */}
              <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 mb-3">
                  1-Click Hackathon Demo Scenarios
                </h3>
                <div className="space-y-2">
                  {DEMO_SCENARIOS.map((sc) => (
                    <button
                      key={sc.id}
                      onClick={() => {
                        setLanguage(sc.language);
                        setNoiseDb(sc.noiseDb);
                        setConfidence(sc.confidence);
                        sendTextTurn(sc.utterance, {
                          lang: sc.language,
                          noise: sc.noiseDb,
                          conf: sc.confidence,
                          bargeIn: sc.id === "hinglish-bargein-hitl",
                        });
                      }}
                      className="w-full text-left p-3 rounded-xl border border-slate-200 hover:border-blue-400 hover:bg-blue-50/50 transition"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-bold text-sm text-slate-900">{sc.label}</span>
                        <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                          {sc.tag}
                        </span>
                      </div>
                      <p className="text-xs text-slate-600 mt-1 italic">"{sc.utterance}"</p>
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Right: Live Dialogue, Read-Back & Action Card */}
            <div className="lg:col-span-7 space-y-4">
              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
                <div className="flex items-center justify-between mb-3">
                  <h2 className="font-bold text-slate-900">Live Spoken Dialogue &amp; Read-Back</h2>
                  <span className="text-xs text-slate-500">Session: {sessionId}</span>
                </div>

                <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
                  {turns.map((t) => (
                    <div
                      key={t.id}
                      className={`p-3 rounded-xl border text-sm ${
                        t.role === "user"
                          ? "bg-slate-50 border-slate-200 ml-6"
                          : t.role === "agent"
                          ? "bg-emerald-50/70 border-emerald-200 mr-6"
                          : "bg-amber-50/70 border-amber-200 text-xs text-amber-900"
                      }`}
                    >
                      <div className="flex items-center justify-between text-[11px] font-bold uppercase text-slate-500 mb-1">
                        <span>
                          {t.role === "user"
                            ? "Munim / Field Rider"
                            : t.role === "agent"
                            ? "VyaparVaani Voice Agent"
                            : "System Telemetry"}
                        </span>
                        <span>
                          {t.ttfaMs ? `${t.ttfaMs} ms • ` : ""}
                          {t.timestamp}
                        </span>
                      </div>
                      <p className="text-slate-900 leading-relaxed">{t.text}</p>
                    </div>
                  ))}
                </div>
              </div>

              {/* Active Staged / Committed Transaction Card */}
              {activeTx && (
                <div className="bg-white rounded-2xl border-2 border-slate-200 p-5 shadow-sm space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-sm text-slate-900">
                          {activeTx.tx_id}
                        </span>
                        <span
                          className={`text-xs font-bold px-2.5 py-0.5 rounded-full border ${statusBadge(
                            activeTx.status
                          )}`}
                        >
                          {activeTx.status}
                        </span>
                      </div>
                      <p className="text-xs text-slate-500 mt-0.5">
                        {activeTx.customer_name || "Pending Clarification"} • Conf:{" "}
                        {activeTx.acoustic_confidence?.toFixed(2) ?? "—"} • Noise: {activeTx.noise_db ?? noiseDb} dB
                      </p>
                    </div>

                    <div className="flex items-center gap-2">
                      {activeTx.status === "PENDING_CONFIRMATION" && (
                        <>
                          <button
                            onClick={confirmActiveTx}
                            disabled={mutating}
                            className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-bold text-sm flex items-center gap-1.5 disabled:opacity-50"
                          >
                            <CheckCircle2 className="w-4 h-4" /> Confirm &amp; Commit
                          </button>
                          <button
                            onClick={undoActiveTx}
                            disabled={mutating}
                            className="px-3 py-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-sm disabled:opacity-50"
                          >
                            Cancel
                          </button>
                        </>
                      )}

                      {activeTx.status === "COMMITTED" && undoSecondsLeft > 0 && (
                        <button
                          onClick={undoActiveTx}
                          disabled={mutating}
                          className="px-4 py-2 rounded-xl bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 font-bold text-sm flex items-center gap-1.5 disabled:opacity-50"
                        >
                          <Undo2 className="w-4 h-4" /> Voice Undo ({undoSecondsLeft}s)
                        </button>
                      )}

                      {activeTx.status === "AWAITING_HITL" && (
                        <button
                          onClick={() => setTab("owner")}
                          className="px-4 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-sm flex items-center gap-1.5"
                        >
                          <ShieldAlert className="w-4 h-4" /> Open Owner HITL Approval
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Clarification helper */}
                  {activeTx.status === "CLARIFICATION_NEEDED" && activeTx.clarification_question && (
                    <div className="bg-rose-50 border border-rose-200 rounded-xl p-3.5 text-sm text-rose-900">
                      <p className="font-bold mb-1">Exception Guard Triggered:</p>
                      <p>{activeTx.clarification_question}</p>
                      <div className="flex flex-wrap gap-2 mt-2.5">
                        <button
                          onClick={() =>
                            sendTextTurn("Patel Provision ko 4 bora cheeni bhejo", {
                              noise: 65,
                              conf: 0.94,
                            })
                          }
                          className="text-xs font-bold px-3 py-1.5 rounded-lg bg-white border border-rose-300 text-rose-800 hover:bg-rose-100"
                        >
                          Clarify: "4 bora cheeni" (Clean Audio)
                        </button>
                        <button
                          onClick={() =>
                            sendTextTurn("Annapurna Mart ko 4 bora madhur sugar bhejo", {
                              noise: 68,
                              conf: 0.94,
                            })
                          }
                          className="text-xs font-bold px-3 py-1.5 rounded-lg bg-white border border-rose-300 text-rose-800 hover:bg-rose-100"
                        >
                          Switch to Available Qty: "4 bora Madhur sugar"
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Line Items & Financials */}
                  {activeTx.items && activeTx.items.length > 0 && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                      <div className="bg-slate-50 rounded-xl p-3.5 border border-slate-200">
                        <h4 className="text-xs font-bold uppercase text-slate-500 mb-2">
                          Extracted SKUs &amp; Financials
                        </h4>
                        <div className="space-y-1.5 text-sm">
                          {activeTx.items.map((it) => (
                            <div key={it.sku} className="flex justify-between">
                              <span className="text-slate-700">
                                {it.qty} {it.unit} × {it.name}
                              </span>
                              <span className="font-semibold">₹{it.line_total.toLocaleString()}</span>
                            </div>
                          ))}
                          <div className="border-t border-slate-200 pt-1.5 mt-1.5 flex justify-between font-bold text-slate-900">
                            <span>Order Total (incl. GST)</span>
                            <span>₹{(activeTx.order_total ?? 0).toLocaleString()}</span>
                          </div>
                          <div className="flex justify-between text-emerald-700 text-xs font-semibold">
                            <span>UPI Payment Staged</span>
                            <span>- ₹{(activeTx.upi_received ?? 0).toLocaleString()}</span>
                          </div>
                          <div className="flex justify-between text-xs font-bold text-slate-700">
                            <span>Projected Khata Balance</span>
                            <span>
                              ₹{(activeTx.projected_balance ?? 0).toLocaleString()} / ₹
                              {(activeTx.customer_credit_limit ?? 0).toLocaleString()}
                            </span>
                          </div>
                        </div>
                      </div>

                      {/* Trace Preview */}
                      <div className="bg-slate-50 rounded-xl p-3.5 border border-slate-200">
                        <h4 className="text-xs font-bold uppercase text-slate-500 mb-2">
                          Agent Workflow Visibility ({activeTx.traces.length} steps)
                        </h4>
                        <div className="space-y-1.5">
                          {activeTx.traces.map((tr) => (
                            <div
                              key={tr.id}
                              className="flex items-center justify-between text-xs bg-white px-2.5 py-1.5 rounded-lg border border-slate-200"
                            >
                              <span className="font-mono font-semibold text-slate-800">
                                {tr.step_order}. {tr.tool_name}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded-md border font-bold ${statusBadge(
                                  tr.status
                                )}`}
                              >
                                {tr.latency_ms}ms • {tr.status}
                              </span>
                            </div>
                          ))}
                        </div>
                      </div>
                    </div>
                  )}

                  {/* WhatsApp Bill Preview */}
                  {activeTx.whatsapp_message && (
                    <div className="bg-emerald-950 text-emerald-50 rounded-xl p-4 text-xs font-mono whitespace-pre-wrap">
                      <div className="text-emerald-300 font-sans font-bold uppercase text-[11px] mb-1.5">
                        Bonus Output — Auto-Generated Regional WhatsApp GST Bill
                      </div>
                      {activeTx.whatsapp_message}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}

        {/* TAB 2: OWNER HITL & WORKFLOW VISIBILITY */}
        {tab === "owner" && dashboard && (
          <div className="space-y-5">
            {/* KPIs */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
                <p className="text-xs font-semibold text-slate-500">Voice Transactions</p>
                <p className="text-2xl font-black text-slate-900 mt-1">
                  {dashboard.kpis.total_transactions}
                </p>
                <p className="text-xs text-emerald-700 font-semibold mt-1">
                  {dashboard.kpis.committed_transactions} committed
                </p>
              </div>
              <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
                <p className="text-xs font-semibold text-slate-500">Straight-Through Auto</p>
                <p className="text-2xl font-black text-slate-900 mt-1">
                  {dashboard.kpis.automation_rate_pct}%
                </p>
                <p className="text-xs text-slate-500 mt-1">
                  {dashboard.kpis.pending_hitl} pending HITL approval
                </p>
              </div>
              <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
                <p className="text-xs font-semibold text-slate-500">Avg Voice TTFA Latency</p>
                <p className="text-2xl font-black text-blue-700 mt-1">
                  {dashboard.kpis.avg_ttfa_ms} ms
                </p>
                <p className="text-xs text-slate-500 mt-1">Sub-second native audio</p>
              </div>
              <div className="bg-white rounded-2xl border border-slate-200 p-4 shadow-sm">
                <p className="text-xs font-semibold text-slate-500">AI Cost vs Manual Baseline</p>
                <p className="text-2xl font-black text-emerald-700 mt-1">
                  ₹{dashboard.kpis.estimated_ai_cost_inr.toFixed(2)}
                </p>
                <p className="text-xs text-slate-500 mt-1">
                  vs ₹{dashboard.kpis.manual_baseline_cost_inr.toFixed(0)} manual (97% saved)
                </p>
              </div>
            </div>

            {/* HITL Queue */}
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
              <h2 className="font-bold text-slate-900 mb-3 flex items-center gap-2">
                <AlertTriangle className="w-5 h-5 text-amber-500" /> Human-in-the-Loop (HITL) Approval Queue
              </h2>
              {dashboard.hitl_queue.length === 0 ? (
                <p className="text-sm text-slate-500">
                  No policy exceptions queued yet. Run Scenario 1 ("Sharma Kirana") in Field Voice Console to trigger a credit-limit HITL gate.
                </p>
              ) : (
                <div className="space-y-3">
                  {dashboard.hitl_queue.map((h) => (
                    <div
                      key={h.id}
                      className={`p-4 rounded-xl border flex flex-wrap items-center justify-between gap-3 ${
                        h.status === "PENDING"
                          ? "bg-amber-50 border-amber-300"
                          : "bg-slate-50 border-slate-200"
                      }`}
                    >
                      <div>
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-slate-900">{h.customer_name}</span>
                          <span className="font-mono text-xs text-slate-500">{h.tx_id}</span>
                          <span className={`text-xs font-bold px-2 py-0.5 rounded-full border ${statusBadge(h.status)}`}>
                            {h.status}
                          </span>
                        </div>
                        <p className="text-sm text-slate-700 mt-1">
                          Order Total: <b>₹{h.requested_total.toLocaleString()}</b> • Reason: {h.reason}
                        </p>
                        {h.approver_name && (
                          <p className="text-xs text-slate-500 mt-0.5">
                            Resolved by {h.approver_name}: {h.approver_note}
                          </p>
                        )}
                      </div>
                      {h.status === "PENDING" && (
                        <div className="flex gap-2">
                          <button
                            onClick={() => handleHitlDecision(h.tx_id, "APPROVE")}
                            disabled={mutating}
                            className="px-4 py-2 rounded-xl bg-teal-700 hover:bg-teal-600 text-white font-bold text-sm flex items-center gap-1.5 disabled:opacity-50"
                          >
                            <CheckCircle2 className="w-4 h-4" /> Approve Once
                          </button>
                          <button
                            onClick={() => handleHitlDecision(h.tx_id, "HOLD")}
                            disabled={mutating}
                            className="px-4 py-2 rounded-xl bg-white hover:bg-rose-50 text-rose-700 border border-rose-300 font-bold text-sm flex items-center gap-1.5 disabled:opacity-50"
                          >
                            <XCircle className="w-4 h-4" /> Hold Order
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
              {/* Action Audit Trace */}
              <div className="lg:col-span-7 bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
                <h2 className="font-bold text-slate-900 mb-3 flex items-center gap-2">
                  <Clock className="w-4 h-4 text-blue-600" /> Live Agent Action Audit Trail
                </h2>
                {dashboard.recent_traces.length === 0 ? (
                  <p className="text-sm text-slate-500">No actions executed yet.</p>
                ) : (
                  <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
                    {dashboard.recent_traces.map((tr) => (
                      <div
                        key={tr.id}
                        className="p-2.5 rounded-xl bg-slate-50 border border-slate-200 flex items-start justify-between gap-3 text-xs"
                      >
                        <div>
                          <div className="font-mono font-bold text-slate-800">
                            [{tr.tx_id}] #{tr.step_order} {tr.tool_name}
                          </div>
                          <div className="text-slate-600 mt-0.5">{tr.summary}</div>
                        </div>
                        <span className={`px-2 py-0.5 rounded-md border font-bold shrink-0 ${statusBadge(tr.status)}`}>
                          {tr.latency_ms}ms • {tr.status}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Bonus Extension: Multi-Audience Summaries */}
              <div className="lg:col-span-5 bg-white rounded-2xl border border-slate-200 p-5 shadow-sm space-y-3">
                <h2 className="font-bold text-slate-900 flex items-center gap-2">
                  <FileText className="w-4 h-4 text-purple-600" /> Bonus: Bilingual Owner EOD Digest
                </h2>
                <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 text-xs text-slate-800">
                  <div className="font-bold text-slate-500 uppercase mb-1">English Summary</div>
                  {dashboard.eod_digest.english_digest}
                </div>
                <div className="bg-indigo-50/70 border border-indigo-200 rounded-xl p-3 text-xs text-slate-900">
                  <div className="font-bold text-indigo-700 uppercase mb-1">Hindi Owner Summary (हिन्दी)</div>
                  {dashboard.eod_digest.hindi_digest}
                </div>
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: INVENTORY, KHATA LEDGER & UNIT ECONOMICS */}
        {tab === "ledger" && dashboard && (
          <div className="space-y-5">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              {/* Customers Khata */}
              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
                <h2 className="font-bold text-slate-900 mb-3">Customer Khata Accounts &amp; Credit Limits</h2>
                <div className="space-y-3">
                  {dashboard.customers.map((c) => {
                    const pct = Math.min(100, Math.round((c.current_balance / c.credit_limit) * 100));
                    return (
                      <div key={c.id} className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                        <div className="flex justify-between text-sm font-bold text-slate-900">
                          <span>
                            {c.name} <span className="text-xs font-normal text-slate-500">({c.city})</span>
                          </span>
                          <span>
                            ₹{c.current_balance.toLocaleString()} / ₹{c.credit_limit.toLocaleString()}
                          </span>
                        </div>
                        <div className="w-full h-2 bg-slate-200 rounded-full mt-2 overflow-hidden">
                          <div
                            className={`h-full rounded-full ${
                              pct > 95 ? "bg-rose-500" : pct > 80 ? "bg-amber-500" : "bg-emerald-500"
                            }`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Inventory */}
              <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
                <h2 className="font-bold text-slate-900 mb-3">Godown Inventory (Live Stock &amp; Reservations)</h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead>
                      <tr className="border-b border-slate-200 text-slate-500 uppercase">
                        <th className="py-2">SKU / Item</th>
                        <th className="py-2">Rate</th>
                        <th className="py-2">Stock</th>
                        <th className="py-2">Reserved</th>
                        <th className="py-2">Avail</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {dashboard.inventory.map((inv) => (
                        <tr key={inv.sku}>
                          <td className="py-2 pr-2">
                            <div className="font-bold text-slate-900">{inv.name}</div>
                            <div className="text-[11px] text-slate-500">
                              Aliases: {inv.aliases.slice(0, 3).join(", ")}
                            </div>
                          </td>
                          <td className="py-2">₹{inv.unit_price}</td>
                          <td className="py-2">{inv.stock_qty}</td>
                          <td className="py-2 text-amber-700 font-semibold">{inv.reserved_qty}</td>
                          <td className="py-2 font-bold text-emerald-700">
                            {inv.available_qty} {inv.unit}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {/* Unit Economics Calculator */}
            <div className="bg-slate-950 text-white rounded-2xl p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
                <div>
                  <h2 className="font-bold text-lg flex items-center gap-2">
                    <IndianRupee className="w-5 h-5 text-emerald-400" /> Commercial Unit Economics Simulator
                  </h2>
                  <p className="text-xs text-slate-400">
                    ₹0.67/tx AI+Cloud cost vs ₹22/tx manual clerk baseline • ₹1,499/mo SaaS ARPU
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-sm font-bold text-sky-300">{msmeScaleCount} Active MSMEs</span>
                  <input
                    type="range"
                    min={10}
                    max={1000}
                    step={10}
                    value={msmeScaleCount}
                    onChange={(e) => setMsmeScaleCount(Number(e.target.value))}
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3 text-sm">
                <div className="bg-slate-900 border border-slate-800 rounded-xl p-3">
                  <div className="text-xs text-slate-400">Monthly Voice Tx (1,500/MSME)</div>
                  <div className="text-xl font-black mt-1">{(msmeScaleCount * 1500).toLocaleString()}</div>
                </div>
                <div className="bg-slate-900 border border-slate-800 rounded-xl p-3">
                  <div className="text-xs text-slate-400">Monthly SaaS ARR Run-Rate</div>
                  <div className="text-xl font-black text-emerald-400 mt-1">
                    ₹{((msmeScaleCount * 1499 * 12) / 100000).toFixed(1)}L / yr
                  </div>
                </div>
                <div className="bg-slate-900 border border-slate-800 rounded-xl p-3">
                  <div className="text-xs text-slate-400">AI + GCP Variable Cost</div>
                  <div className="text-xl font-black text-sky-300 mt-1">
                    ₹{Math.round(msmeScaleCount * 1500 * 0.67).toLocaleString()} / mo
                  </div>
                </div>
                <div className="bg-slate-900 border border-slate-800 rounded-xl p-3">
                  <div className="text-xs text-slate-400">Gross Margin / Customer ROI</div>
                  <div className="text-xl font-black text-amber-300 mt-1">~78% / 12x</div>
                </div>
              </div>
            </div>

            {/* Double-Entry Ledger */}
            <div className="bg-white rounded-2xl border border-slate-200 p-5 shadow-sm">
              <h2 className="font-bold text-slate-900 mb-3">Double-Entry Khata Ledger Log</h2>
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-500 uppercase">
                      <th className="py-2">Entry ID</th>
                      <th className="py-2">Customer</th>
                      <th className="py-2">Type</th>
                      <th className="py-2">Amount</th>
                      <th className="py-2">Balance After</th>
                      <th className="py-2">Description</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {dashboard.ledger_entries.map((le) => (
                      <tr key={le.id}>
                        <td className="py-2 font-mono">{le.id}</td>
                        <td className="py-2 font-semibold">{le.customer_id}</td>
                        <td className="py-2">
                          <span className="px-2 py-0.5 rounded bg-slate-100 font-bold">{le.entry_type}</span>
                        </td>
                        <td className="py-2 font-bold">₹{le.amount.toLocaleString()}</td>
                        <td className="py-2 font-bold text-slate-900">₹{le.balance_after.toLocaleString()}</td>
                        <td className="py-2 text-slate-600">{le.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
