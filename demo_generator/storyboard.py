"""
Timed storyboard for the VyaparVaani 2-minute hackathon demo video.
Covers all 5 hackathon evaluation criteria + Bonus Extension.
"""

SCENES = [
    {
        "id": "01_intro",
        "duration_sec": 12,
        "speaker": "narrator",
        "voice_style": "narrator",
        "mix_mandi_noise": False,
        "caption": "VyaparVaani — Real-Time Voice-to-Action Ops Copilot (Team Agent Zero)",
        "script": (
            "Meet VyaparVaani, built by Team Agent Zero. Across India's wholesale mandis, orders and Khata updates "
            "arrive as noisy Hinglish and Tanglish calls. Powered by Gemini Live API, VyaparVaani converts live speech "
            "into verified Inventory, Ledger, and GST billing actions in under 500 milliseconds."
        ),
    },
    {
        "id": "02_hinglish_bargein",
        "duration_sec": 18,
        "speaker": "munim_hinglish",
        "voice_style": "customer_hi",
        "mix_mandi_noise": True,
        "caption": "Criterion 1 & 2: Hinglish Speech + Mid-Sentence Barge-In under 76 dB Mandi Noise",
        "script": (
            "Sharma Kirana ko baarah... ruko, aath peti Fortune oil aur paanch bora atta bhejo, "
            "chaar hazaar rupaye UPI jama karo."
        ),
    },
    {
        "id": "03_hitl_gate",
        "duration_sec": 20,
        "speaker": "narrator",
        "voice_style": "narrator",
        "mix_mandi_noise": False,
        "caption": "Criterion 3 & 4: Multi-Step Tools + Credit Breach Routed to 1-Tap Owner HITL",
        "script": (
            "Notice how VyaparVaani corrected 12 peti to 8 peti mid-sentence, reserved godown stock, staged the "
            "4,000 rupee UPI receipt, and flagged a credit-limit breach—pausing commit for one-tap Owner approval. "
            "The Owner approves once, committing the ledger and generating a Hindi WhatsApp GST bill."
        ),
    },
    {
        "id": "04_tanglish_undo",
        "duration_sec": 22,
        "speaker": "narrator",
        "voice_style": "narrator",
        "mix_mandi_noise": False,
        "caption": "Criterion 2 & Safety: Tanglish Straight-Through Order + Read-Back + 60s Voice Undo",
        "script": (
            "Next, a Tanglish order for Lakshmi Stores passes stock and credit checks automatically. "
            "VyaparVaani speaks a concise Tanglish read-back confirmation, commits the invoice, and provides "
            "a 60-second Voice Undo—instantly rolling back inventory and Khata balance if the user corrects it."
        ),
    },
    {
        "id": "05_noise_stock_guard",
        "duration_sec": 18,
        "speaker": "narrator",
        "voice_style": "narrator",
        "mix_mandi_noise": False,
        "caption": "Criterion 4: 82 dB Horn Noise Confidence Guard & Stockout Exception Handling",
        "script": (
            "When 82 decibel traffic noise drops speech confidence below 0.78, or when requested sugar exceeds "
            "godown stock, VyaparVaani never guesses—it asks a targeted clarification and suggests alternate SKUs."
        ),
    },
    {
        "id": "06_visibility_roi",
        "duration_sec": 18,
        "speaker": "narrator",
        "voice_style": "narrator",
        "mix_mandi_noise": False,
        "caption": "Criterion 5 & Bonus: Latency Telemetry, Action Audit Trail, Bilingual Digest & Unit Economics",
        "script": (
            "Finally, the Owner Console displays sub-500 millisecond latency, an immutable tool-by-tool action trace, "
            "bilingual English and Hindi end-of-day summaries, and unit economics of 67 paise per transaction—"
            "delivering 12x ROI for Indian MSMEs."
        ),
    },
]
