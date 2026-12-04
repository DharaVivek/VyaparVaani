"""
Generates AI voiceover tracks for each storyboard scene.
Priority order:
  1. Gemini Native Audio (google-genai) when GEMINI_API_KEY or USE_VERTEX_AI=true is set
  2. Neural Edge TTS (edge-tts, Indian English + Hindi voices)
  3. macOS built-in `say` fallback (fully offline)
Optionally mixes realistic 75 dB mandi background noise onto customer speech scenes.
"""

import asyncio
import os
import subprocess
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from dotenv import load_dotenv

from storyboard import SCENES

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

OUT_AUDIO_DIR = Path(__file__).resolve().parent / "output" / "audio"
OUT_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def _mix_mandi_noise(wav_in: Path, wav_out: Path, noise_level: float = 0.045) -> None:
    with wave.open(str(wav_in), "rb") as rf:
        params = rf.getparams()
        raw = rf.readframes(rf.getnframes())
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    rng = np.random.default_rng(42)
    white = rng.normal(0, 1, size=len(samples))
    # Simple low-pass pink-like rumble for mandi/traffic background
    kernel = np.ones(12, dtype=np.float32) / 12.0
    rumble = np.convolve(white, kernel, mode="same").astype(np.float32)
    mixed = np.clip(samples + rumble * noise_level, -0.98, 0.98)
    pcm = (mixed * 32767.0).astype(np.int16)
    with wave.open(str(wav_out), "wb") as wf:
        wf.setparams(params)
        wf.writeframes(pcm.tobytes())


async def _synth_gemini(text: str, voice_style: str, out_wav: Path) -> bool:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    use_vertex = os.getenv("USE_VERTEX_AI", "false").lower() == "true"
    project = os.getenv("GOOGLE_CLOUD_PROJECT", "").strip()
    if not api_key and not (use_vertex and project):
        return False

    try:
        from google import genai
        from google.genai import types

        api_ver = os.getenv("GEMINI_API_VERSION", "v1alpha")
        client = (
            genai.Client(
                vertexai=True,
                project=project,
                location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
            )
            if use_vertex
            else genai.Client(api_key=api_key, http_options={"api_version": api_ver})
        )
        model = os.getenv("GEMINI_LIVE_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025")
        voice_name = "Puck" if "customer" in voice_style else os.getenv("GEMINI_VOICE_NAME", "Aoede")
        config = types.LiveConnectConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice_name)
                )
            ),
            system_instruction=types.Content(
                parts=[
                    types.Part(
                        text="Read the user's exact script aloud naturally with clear Indian pronunciation. Do not add extra words."
                    )
                ]
            ),
        )
        pcm_chunks = bytearray()
        async with client.aio.live.connect(model=model, config=config) as session:
            await session.send_realtime_input(text=f"Speak this exact script verbatim:\n{text}")
            async for resp in session.receive():
                sc = resp.server_content
                if sc and sc.model_turn:
                    for part in sc.model_turn.parts:
                        if part.inline_data and part.inline_data.data:
                            pcm_chunks.extend(part.inline_data.data)
                if sc and sc.turn_complete:
                    break

        if not pcm_chunks:
            return False

        with wave.open(str(out_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(24000)
            wf.writeframes(bytes(pcm_chunks))
        return True
    except Exception as exc:
        print(f"  [Gemini TTS fallback triggered]: {exc}")
        return False


async def _synth_edge_tts(text: str, voice_style: str, out_wav: Path) -> bool:
    try:
        import edge_tts

        voice = "hi-IN-MadhurNeural" if "customer" in voice_style else "en-IN-NeerjaNeural"
        mp3_tmp = out_wav.with_suffix(".mp3")
        comm = edge_tts.Communicate(text, voice=voice, rate="+4%")
        await comm.save(str(mp3_tmp))
        subprocess.run(
            [FFMPEG, "-y", "-i", str(mp3_tmp), "-ar", "24000", "-ac", "1", str(out_wav)],
            check=True,
            capture_output=True,
        )
        mp3_tmp.unlink(missing_ok=True)
        return True
    except Exception as exc:
        print(f"  [edge-tts fallback triggered]: {exc}")
        return False


def _synth_macos_say(text: str, voice_style: str, out_wav: Path) -> None:
    aiff_tmp = out_wav.with_suffix(".aiff")
    voice = "Lekha" if "customer" in voice_style else "Rishi"
    # Fallback to default system voice if Lekha/Rishi unavailable
    res = subprocess.run(["say", "-v", voice, "-o", str(aiff_tmp), text], capture_output=True)
    if res.returncode != 0:
        subprocess.run(["say", "-o", str(aiff_tmp), text], check=True)
    subprocess.run(
        [FFMPEG, "-y", "-i", str(aiff_tmp), "-ar", "24000", "-ac", "1", str(out_wav)],
        check=True,
        capture_output=True,
    )
    aiff_tmp.unlink(missing_ok=True)


async def generate_all_voiceovers() -> list[dict]:
    results = []
    force_tts = os.getenv("FORCE_TTS", "0") == "1"
    for scene in SCENES:
        raw_wav = OUT_AUDIO_DIR / f"{scene['id']}_raw.wav"
        final_wav = OUT_AUDIO_DIR / f"{scene['id']}.wav"

        if not force_tts and final_wav.exists() and final_wav.stat().st_size > 1000:
            with wave.open(str(final_wav), "rb") as wf:
                dur = wf.getnframes() / float(wf.getframerate())
            print(f"Reusing existing {final_wav.name} ({dur:.2f}s)")
            results.append({**scene, "wav_path": str(final_wav), "actual_duration": dur, "tts_backend": "cached"})
            continue

        print(f"Synthesizing {scene['id']} ({scene['voice_style']})...")
        ok = await _synth_gemini(scene["script"], scene["voice_style"], raw_wav)
        backend_used = "gemini_live" if ok else ""

        if not ok:
            ok = await _synth_edge_tts(scene["script"], scene["voice_style"], raw_wav)
            backend_used = "edge_tts" if ok else ""

        if not ok:
            _synth_macos_say(scene["script"], scene["voice_style"], raw_wav)
            backend_used = "macos_say"

        if scene.get("mix_mandi_noise"):
            _mix_mandi_noise(raw_wav, final_wav)
        else:
            final_wav.write_bytes(raw_wav.read_bytes())

        with wave.open(str(final_wav), "rb") as wf:
            dur = wf.getnframes() / float(wf.getframerate())

        print(f"  -> {final_wav.name} ({dur:.2f}s via {backend_used})")
        results.append({**scene, "wav_path": str(final_wav), "actual_duration": dur, "tts_backend": backend_used})
    return results


if __name__ == "__main__":
    asyncio.run(generate_all_voiceovers())
