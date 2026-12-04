"""
Playwright UI Agent that drives VyaparVaani in Google Chrome and records a 1280x800 video
synchronized to the generated AI voiceover track durations.
"""

import json
import os
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

OUT_VIDEO_DIR = Path(__file__).resolve().parent / "output" / "video"
OUT_VIDEO_DIR.mkdir(parents=True, exist_ok=True)


def _set_caption(page, text: str):
    page.evaluate(
        """(captionText) => {
            let bar = document.getElementById('vv-demo-caption');
            if (!bar) {
                bar = document.createElement('div');
                bar.id = 'vv-demo-caption';
                bar.style.cssText = [
                    'position:fixed', 'bottom:16px', 'left:50%', 'transform:translateX(-50%)',
                    'background:rgba(15,23,42,0.92)', 'color:#f8fafc', 'padding:10px 20px',
                    'border-radius:999px', 'font-family:system-ui,-apple-system,sans-serif',
                    'font-size:14px', 'font-weight:700', 'z-index:99999',
                    'border:1px solid rgba(56,189,248,0.5)', 'box-shadow:0 8px 24px rgba(0,0,0,0.3)',
                    'max-width:90vw', 'text-align:center', 'pointer-events:none'
                ].join(';');
                document.body.appendChild(bar);
            }
            bar.textContent = captionText;
        }""",
        text,
    )


def record_ui_walkthrough(app_url: str, scene_timings: list[dict]) -> Path:
    timing_map = {s["id"]: max(4.0, float(s["padded_duration"])) for s in scene_timings}
    caption_map = {s["id"]: s["caption"] for s in scene_timings}

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)

        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            record_video_dir=str(OUT_VIDEO_DIR),
            record_video_size={"width": 1280, "height": 800},
        )
        page = context.new_page()
        page.goto(app_url, wait_until="networkidle")

        # Reset demo state cleanly first
        reset_btn = page.get_by_role("button", name="Reset")
        if reset_btn.is_visible():
            reset_btn.click()
            time.sleep(0.8)

        # Scene 1: Intro on Field Voice Console
        _set_caption(page, caption_map["01_intro"])
        time.sleep(timing_map["01_intro"])

        # Scene 2: Run Scenario 1 (Hinglish + Barge-In + HITL Credit Breach)
        _set_caption(page, caption_map["02_hinglish_bargein"])
        page.get_by_text("1. Hinglish + Barge-In + HITL Credit Breach").click()
        time.sleep(timing_map["02_hinglish_bargein"])

        # Scene 3: Jump to Owner HITL & Workflow Trace -> Approve Once -> Show WhatsApp & Trace
        _set_caption(page, caption_map["03_hitl_gate"])
        page.get_by_role("button", name="Open Owner HITL Approval").click()
        time.sleep(max(2.0, timing_map["03_hitl_gate"] * 0.4))
        approve_btn = page.get_by_role("button", name="Approve Once").first
        if approve_btn.is_visible():
            approve_btn.click()
        time.sleep(max(2.0, timing_map["03_hitl_gate"] * 0.6))

        # Scene 4: Back to Field Voice Console -> Tanglish Straight-Through -> Confirm -> Voice Undo
        _set_caption(page, caption_map["04_tanglish_undo"])
        page.get_by_role("button", name="Field Voice Console").click()
        time.sleep(0.8)
        page.get_by_text("2. Tanglish + Straight-Through + Read-Back").click()
        time.sleep(max(2.5, timing_map["04_tanglish_undo"] * 0.35))
        confirm_btn = page.get_by_role("button", name="Confirm & Commit")
        if confirm_btn.is_visible():
            confirm_btn.click()
        time.sleep(max(2.5, timing_map["04_tanglish_undo"] * 0.35))
        undo_btn = page.locator("button:has-text('Voice Undo')").first
        if undo_btn.is_visible():
            undo_btn.click()
        time.sleep(max(1.5, timing_map["04_tanglish_undo"] * 0.30 - 0.8))

        # Scene 5: 82 dB Horn Noise & Stockout Exception
        _set_caption(page, caption_map["05_noise_stock_guard"])
        page.get_by_text("3. 82 dB Horn Noise (Low-Confidence Guard)").click()
        time.sleep(max(2.0, timing_map["05_noise_stock_guard"] * 0.5))
        page.get_by_text("4. Stockout Exception & Alternate SKU").click()
        time.sleep(max(2.0, timing_map["05_noise_stock_guard"] * 0.5))

        # Scene 6: Owner Digest & Inventory/Khata/Unit Economics
        _set_caption(page, caption_map["06_visibility_roi"])
        page.get_by_role("button", name="Owner HITL & Workflow Trace").click()
        time.sleep(max(2.0, timing_map["06_visibility_roi"] * 0.45))
        page.get_by_role("button", name="Inventory, Khata Ledger & ROI").click()
        page.evaluate("window.scrollTo(0, 260)")
        time.sleep(max(2.0, timing_map["06_visibility_roi"] * 0.55))

        video_path = Path(page.video.path())
        context.close()
        browser.close()

    return video_path


if __name__ == "__main__":
    timings_file = Path(__file__).resolve().parent / "output" / "timings.json"
    timings = json.loads(timings_file.read_text())
    url = os.getenv("DEMO_APP_URL", "http://127.0.0.1:8080")
    out = record_ui_walkthrough(url, timings)
    print("Recorded raw video:", out)
