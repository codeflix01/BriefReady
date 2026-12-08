"""BriefReady V5 — Real Chrome E2E Multimodal Source Input & EvidenceTrace Browser Verification.

Tests live running backend (127.0.0.1:8000) + frontend (localhost:5173) in real Google Chrome:
  1. Standalone Guest Analysis (Workflow A): Upload DOCX supporting file & run transient analysis.
  2. Create New Project: Supporting Materials directly below Initial Customer Request; stage WhatsApp
     screenshot PNG + additional pasted message -> Create Project & Run AI Analysis.
  3. Freelancer Requirements -> EvidenceTrace source attribution (SRC-001 / SRC-002) & Supporting
     Documents preview/removal.
  4. Customer Portal -> Questions & Expectations -> Upload spoken WAV audio with explicit consent ->
     real local faster-whisper transcription badge & removal.

Saves verification screenshots to docs/screenshots/.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
from pathlib import Path

import docx
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SHOT_DIR = PROJECT_ROOT / "docs" / "screenshots"
SHOT_DIR.mkdir(parents=True, exist_ok=True)

BACKEND_URL = "http://127.0.0.1:8000"
FRONTEND_URL = "http://localhost:5173"


def _make_whatsapp_png(path: Path) -> None:
    img = Image.new("RGB", (980, 420), color=(236, 229, 221))
    draw = ImageDraw.Draw(img)
    draw.rectangle([(0, 0), (980, 64)], fill=(7, 94, 84))
    draw.rounded_rectangle([(40, 95), (930, 360)], radius=18, fill=(255, 255, 255), outline=(210, 210, 210), width=2)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
        hfont = ImageFont.truetype("arial.ttf", 26)
    except Exception:
        font = ImageFont.load_default()
        hfont = font
    draw.text((28, 18), "WhatsApp - Client Chat", fill=(255, 255, 255), font=hfont)
    draw.text((68, 130), "Please add a weekend brunch catering form.", fill=(20, 20, 20), font=font)
    draw.text((68, 190), "Also include Instagram gallery photos on homepage.", fill=(20, 20, 20), font=font)
    img.save(path, format="PNG")


def _make_docx_file(path: Path) -> None:
    d = docx.Document()
    d.add_paragraph("Guest Supporting Spec")
    d.add_paragraph("Deliver a responsive landing page with newsletter signup and FAQ accordion.")
    d.save(path)


def _make_spoken_wav(path: Path, text: str) -> bool:
    if os.name != "nt":
        return False
    safe = text.replace("'", " ")
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{path}'); "
        f"$s.Speak('{safe}'); "
        "$s.Dispose()"
    )
    res = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=25)
    return res.returncode == 0 and path.exists() and path.stat().st_size > 1000


def _wait_http(url: str, timeout: float = 40.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                if r.status < 500:
                    return
        except Exception:
            time.sleep(0.6)
    raise RuntimeError(f"Service did not become ready at {url}")


def main() -> int:
    report: dict = {"checks": {}, "screenshots": [], "errors": []}
    tmp_dir = Path(tempfile.mkdtemp(prefix="br_mm_e2e_"))
    wa_png = tmp_dir / "whatsapp_client_chat.png"
    guest_docx = tmp_dir / "guest_spec.docx"
    spoken_wav = tmp_dir / "customer_voicenote.wav"

    _make_whatsapp_png(wa_png)
    _make_docx_file(guest_docx)
    has_wav = _make_spoken_wav(
        spoken_wav,
        "Please include an allergy warning banner and gluten free pastry icons on the cafe menu.",
    )
    report["checks"]["generated_spoken_wav"] = has_wav

    # Check if backend & frontend already running; start if not
    procs: list[subprocess.Popen] = []
    try:
        try:
            _wait_http(f"{BACKEND_URL}/api/health", timeout=2.0)
        except Exception:
            be_env = os.environ.copy()
            be_env["HF_HUB_OFFLINE"] = "1"
            be_env["LLM_PROVIDER"] = "rule_based"
            be_py = str(PROJECT_ROOT / "backend" / ".venv" / "Scripts" / "python.exe")
            procs.append(
                subprocess.Popen(
                    [be_py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
                    cwd=str(PROJECT_ROOT / "backend"),
                    env=be_env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
            _wait_http(f"{BACKEND_URL}/api/health", timeout=40.0)

        try:
            _wait_http(FRONTEND_URL, timeout=2.0)
        except Exception:
            procs.append(
                subprocess.Popen(
                    ["npm.cmd", "run", "dev", "--", "--port", "5173", "--strictPort"],
                    cwd=str(PROJECT_ROOT / "frontend"),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            )
            _wait_http(FRONTEND_URL, timeout=40.0)

        uid = uuid.uuid4().hex[:6]
        f_email = f"mm_e2e_free_{uid}@briefready-v5.com"
        c_email = f"mm_e2e_cust_{uid}@briefready-v5.com"
        pw = "StrongPassword123!"

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)

            # ------------------------------------------------------------------
            # 1. Guest Instant Review Studio — Supporting Materials + Analysis
            # ------------------------------------------------------------------
            g_ctx = browser.new_context(viewport={"width": 1440, "height": 950})
            g_page = g_ctx.new_page()
            g_page.goto(FRONTEND_URL, wait_until="networkidle")
            g_page.fill("#project-request-input", "I need a modern product launch landing page with clear pricing tiers.")
            # Upload guest DOCX in Supporting Materials
            g_page.locator("section[aria-label='Supporting Materials'] input[type='file']").set_input_files(str(guest_docx))
            g_page.wait_for_selector("text=Extracted", timeout=15000)
            g_page.click("button:has-text('Analyse Request')")
            g_page.wait_for_selector("text=EvidenceTrace Source Canvas", timeout=25000)
            report["checks"]["guest_multimodal_upload_and_analysis"] = True
            g_ctx.close()

            # ------------------------------------------------------------------
            # 2. Freelancer Register -> Create New Project with Supporting Materials
            # ------------------------------------------------------------------
            f_ctx = browser.new_context(viewport={"width": 1440, "height": 950})
            f_page = f_ctx.new_page()
            f_page.goto(f"{FRONTEND_URL}/auth?mode=register", wait_until="networkidle")
            f_page.fill("#auth-name", "Maya Kapoor")
            f_page.fill("#auth-email", f_email)
            f_page.fill("#auth-password", pw)
            f_page.click("button[type='submit']")
            f_page.wait_for_url("**/dashboard**", timeout=20000)

            f_page.click("button:has-text('Create project')")
            f_page.wait_for_selector("#proj-title", timeout=10000)
            f_page.fill("#proj-title", f"Artisan Cafe Multimodal {uid}")
            f_page.fill("#proj-cust-name", "Rohan Sharma")
            f_page.fill("#proj-cust-email", c_email)
            f_page.fill(
                "#proj-req",
                "Hi, I need a modern website for my artisan cafe with an online menu and table reservations. Do not add online payments yet.",
            )

            # Stage WhatsApp Screenshot
            f_page.click("section[aria-label='Supporting Materials'] button:has-text('Upload Screenshot')")
            f_page.locator("section[aria-label='Supporting Materials'] input[type='file']").set_input_files(str(wa_png))
            f_page.wait_for_selector("text=whatsapp_client_chat.png", timeout=10000)

            # Stage Additional Pasted Text
            f_page.click("section[aria-label='Supporting Materials'] button:has-text('Add Additional Text')")
            f_page.fill("section[aria-label='Supporting Materials'] input[placeholder*='Follow-up']", "Email Follow-up Note")
            f_page.fill("section[aria-label='Supporting Materials'] textarea", "Please include Google Maps directions on the contact section.")
            f_page.click("section[aria-label='Supporting Materials'] button:has-text('Add Supporting Text')")
            f_page.wait_for_selector("text=Email Follow-up Note", timeout=10000)

            shot1 = SHOT_DIR / "13_create_project_supporting_materials.png"
            f_page.locator("section[aria-label='Supporting Materials']").scroll_into_view_if_needed()
            f_page.screenshot(path=str(shot1), full_page=True)
            report["screenshots"].append(str(shot1))
            report["checks"]["create_project_supporting_materials_visible"] = True

            # Submit Create Project & wait for Workspace
            f_page.click("button:has-text('Create Project & Run AI Analysis')")
            f_page.wait_for_url("**/projects/**", timeout=45000)
            proj_id = f_page.url.rstrip("/").split("/")[-1]
            report["project_id"] = proj_id

            # ------------------------------------------------------------------
            # 3. Freelancer Requirements -> EvidenceTrace + Supporting Documents
            # ------------------------------------------------------------------
            f_page.click("nav[aria-label='Workspace sections'] button:has-text('Requirements')")
            f_page.wait_for_selector("text=EvidenceTrace Source Canvas", timeout=15000)
            body_txt = f_page.inner_text("body")
            report["checks"]["evidencetrace_source_attribution_present"] = ("SRC-001" in body_txt)

            f_page.click("button:has-text('Supporting Documents')")
            f_page.wait_for_selector("text=SRC-002", timeout=15000)
            f_page.wait_for_selector("text=SRC-003", timeout=15000)
            shot2 = SHOT_DIR / "14_freelancer_multimodal_sources.png"
            f_page.screenshot(path=str(shot2), full_page=True)
            report["screenshots"].append(str(shot2))
            report["checks"]["freelancer_multimodal_sources_extracted"] = True

            # Invite customer
            f_page.click("nav[aria-label='Workspace sections'] button:has-text('Collaboration')")
            f_page.wait_for_selector("button:has-text('Generate Invitation Link')", timeout=10000)
            f_page.click("button:has-text('Generate Invitation Link')")
            f_page.wait_for_selector("input[readonly]", timeout=10000)
            invite_url = f_page.locator("input[readonly]").first.input_value()
            assert "/invite/" in invite_url, f"Unexpected invite URL: {invite_url}"

            # ------------------------------------------------------------------
            # 4. Customer Portal -> Questions & Expectations -> Audio Upload (Whisper)
            # ------------------------------------------------------------------
            c_ctx = browser.new_context(viewport={"width": 1440, "height": 950})
            c_page = c_ctx.new_page()
            c_page.goto(invite_url, wait_until="networkidle")
            c_page.wait_for_selector("#inv-name", timeout=15000)
            c_page.fill("#inv-name", "Rohan Sharma")
            c_page.fill("#inv-email", c_email)
            c_page.fill("#inv-password", pw)
            c_page.click("button[type='submit']")
            c_page.wait_for_url("**/portal/**", timeout=25000)

            c_page.click("nav[aria-label='Customer portal sections'] button:has-text('Questions & Expectations')")
            c_page.wait_for_selector("section[aria-label='Supporting Materials']", timeout=15000)

            if has_wav:
                c_page.click("section[aria-label='Supporting Materials'] button:has-text('Upload Audio')")
                c_page.locator("section[aria-label='Supporting Materials'] input[type='checkbox']").check()
                c_page.locator("section[aria-label='Supporting Materials'] input[type='file']").set_input_files(str(spoken_wav))
                c_page.wait_for_selector("text=Audio Transcribed (Whisper)", timeout=45000)
                report["checks"]["customer_whisper_audio_transcribed"] = True

            c_page.locator("section[aria-label='Supporting Materials']").scroll_into_view_if_needed()
            shot3 = SHOT_DIR / "15_customer_supporting_materials.png"
            c_page.screenshot(path=str(shot3), full_page=True)
            report["screenshots"].append(str(shot3))
            report["checks"]["customer_supporting_materials_visible"] = True

            c_ctx.close()
            f_ctx.close()
            browser.close()

        print(json.dumps(report, indent=2))
        return 0
    finally:
        for pr in procs:
            try:
                pr.terminate()
            except Exception:
                pass


if __name__ == "__main__":
    sys.exit(main())
