# VyaparVaani Automated AI Demo Video Setup

This folder generates a complete **AI-voiced & browser-automated hackathon demo video** (`output/VyaparVaani_Demo_Final.mp4`) synchronized to the live VyaparVaani UI.

## How AI Voice Generation Works
`generate_voiceover.py` automatically picks the highest-quality voice engine available:
1. **Gemini Live API (`google-genai`)** — used automatically once you set `GEMINI_API_KEY` or `USE_VERTEX_AI=true` + `GOOGLE_CLOUD_PROJECT` in `../.env`. Uses Gemini native audio (`Puck` for noisy Hinglish customer turns + `Aoede` for narrator) and mixes realistic 75 dB mandi noise onto customer audio.
2. **Neural `edge-tts` (`en-IN-NeerjaNeural` & `hi-IN-MadhurNeural`)** — automatic fallback if no Gemini key is configured yet.
3. **macOS `say`** — offline fallback.

## Run Once Your APIs / App Are Ready
```bash
cd /Users/dharavivek/Desktop/BuilWithGemini/demo_generator

# Optional: record against your deployed Cloud Run URL instead of localhost:8080
# export DEMO_APP_URL="https://vyaparvaani-xxxx.a.run.app"

.venv/bin/python build_demo_video.py
```

Output video will be saved to:
`demo_generator/output/VyaparVaani_Demo_Final.mp4`
