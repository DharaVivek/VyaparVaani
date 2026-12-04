"""
One-command orchestrator to generate an AI-voiced + AI-driven hackathon demo video:
  1. Generates AI voiceover WAVs (Gemini Live API -> edge-tts -> macOS say)
  2. Concatenates audio with clean 0.6s scene gaps
  3. Drives live VyaparVaani UI via Playwright Chrome agent
  4. Muxes video + AI audio into output/VyaparVaani_Demo_Final.mp4
"""

import asyncio
import json
import os
import subprocess
import time
import urllib.request
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np

from generate_voiceover import generate_all_voiceovers
from record_demo import record_ui_walkthrough

ROOT_DIR = Path(__file__).resolve().parents[1]
OUT_DIR = Path(__file__).resolve().parent / "output"
OUT_DIR.mkdir(parents=True, exist_ok=True)
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()


def _ensure_server_running(url: str) -> subprocess.Popen | None:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=2) as r:
            if r.status == 200:
                print(f"Using running server at {url}")
                return None
    except Exception:
        pass

    print(f"Starting local server for recording at {url} ...")
    uvicorn_bin = str(ROOT_DIR / "backend" / ".venv" / "bin" / "uvicorn")
    proc = subprocess.Popen(
        [uvicorn_bin, "app.main:app", "--host", "127.0.0.1", "--port", "8080"],
        cwd=str(ROOT_DIR / "backend"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(30):
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1):
                return proc
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("Could not start local server on port 8080")


def _concat_wavs(scenes: list[dict], out_wav: Path, gap_sec: float = 0.8) -> list[dict]:
    sr = 24000
    gap_samples = np.zeros(int(sr * gap_sec), dtype=np.int16)
    all_pcm = []
    timings = []

    for sc in scenes:
        with wave.open(sc["wav_path"], "rb") as wf:
            frames = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        all_pcm.append(frames)
        all_pcm.append(gap_samples)
        padded = (len(frames) / sr) + gap_sec
        timings.append({**sc, "padded_duration": round(padded, 2)})

    merged = np.concatenate(all_pcm)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(merged.tobytes())

    return timings


def main():
    app_url = os.getenv("DEMO_APP_URL", "http://127.0.0.1:8080")
    srv_proc = _ensure_server_running(app_url)
    try:
        print("Step 1/3: Generating AI voiceover tracks...")
        scenes = asyncio.run(generate_all_voiceovers())

        full_audio = OUT_DIR / "full_voiceover.wav"
        timings = _concat_wavs(scenes, full_audio, gap_sec=0.8)
        (OUT_DIR / "timings.json").write_text(json.dumps(timings, indent=2))

        print("Step 2/3: Recording live Playwright UI walkthrough...")
        raw_video = record_ui_walkthrough(app_url, timings)

        final_mp4 = OUT_DIR / "VyaparVaani_Demo_Final.mp4"
        print("Step 3/3: Muxing AI audio + HD video into", final_mp4)
        subprocess.run(
            [
                FFMPEG,
                "-y",
                "-i",
                str(raw_video),
                "-i",
                str(full_audio),
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-shortest",
                str(final_mp4),
            ],
            check=True,
        )
        print("SUCCESS! Demo video created at:", final_mp4)
    finally:
        if srv_proc is not None:
            srv_proc.terminate()
            srv_proc.wait(timeout=5)


if __name__ == "__main__":
    main()
