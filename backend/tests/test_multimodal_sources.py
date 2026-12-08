"""BriefReady V5 — Multimodal Source Input, EvidenceTrace Attribution & Security Regression Suite."""

from __future__ import annotations

import asyncio
import io
import os
import subprocess
import tempfile
import uuid
import wave
from unittest.mock import AsyncMock, MagicMock, patch

import docx
import pymupdf
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont

from app.ai.agents.document_agent import (
    extract_multimodal_source_async,
    extract_url_content_async,
    transcribe_audio_bytes,
)
from app.main import app
from app.security.auth import validate_safe_external_url

client = TestClient(app)


def _reg_and_token(email: str, name: str, role: str = "freelancer") -> str:
    r = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": name, "password": "StrongPassword123!", "role": role},
    )
    if r.status_code == 201:
        return r.json()["access_token"]
    r2 = client.post("/api/auth/login", json={"email": email, "password": "StrongPassword123!"})
    assert r2.status_code == 200, r2.text
    return r2.json()["access_token"]


def _make_whatsapp_screenshot_png(lines: list[str]) -> bytes:
    """Render a crisp, high-contrast WhatsApp-style screenshot image for genuine RapidOCR testing."""
    img = Image.new("RGB", (980, 420), color=(236, 229, 221))
    draw = ImageDraw.Draw(img)
    # Header bar
    draw.rectangle([(0, 0), (980, 64)], fill=(7, 94, 84))
    # Message bubble
    draw.rounded_rectangle([(40, 95), (930, 360)], radius=18, fill=(255, 255, 255), outline=(210, 210, 210), width=2)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
        header_font = ImageFont.truetype("arial.ttf", 26)
    except Exception:
        font = ImageFont.load_default()
        header_font = font

    draw.text((28, 18), "Client WhatsApp Chat", fill=(255, 255, 255), font=header_font)
    y = 125
    for line in lines:
        draw.text((68, y), line, fill=(20, 20, 20), font=font)
        y += 52

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_two_page_pdf() -> bytes:
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Page 1: General overview of the YouTube video editing brief.", fontsize=12)
    p2 = doc.new_page()
    p2.insert_text((72, 72), "Page 2: Please include burned-in English captions.", fontsize=12)
    p2.insert_text((72, 100), "Deliver final videos in 4K 60fps MP4 format.", fontsize=12)
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_docx_bytes() -> bytes:
    d = docx.Document()
    d.add_paragraph("Project Addendum Document")
    d.add_paragraph("We require multi-language Spanish subtitles and a thumbnail PSD file.")
    table = d.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Deliverable"
    table.cell(0, 1).text = "Format"
    table.cell(1, 0).text = "YouTube Intro Bumper"
    table.cell(1, 1).text = "1080p MP4 with transparent alpha overlay"
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _make_silent_wav_bytes(duration_sec: float = 1.0, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * int(duration_sec * sample_rate))
    return buf.getvalue()


def _make_spoken_wav_bytes(spoken_text: str) -> bytes | None:
    """Use built-in Windows SAPI System.Speech to produce genuine spoken English WAV for live Whisper testing."""
    if os.name != "nt":
        return None
    tmp_path = os.path.join(tempfile.gettempdir(), f"briefready_sapi_{uuid.uuid4().hex[:8]}.wav")
    safe_text = spoken_text.replace("'", " ")
    ps_cmd = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{tmp_path}'); "
        f"$s.Speak('{safe_text}'); "
        "$s.Dispose()"
    )
    try:
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, timeout=20)
        if res.returncode == 0 and os.path.exists(tmp_path) and os.path.getsize(tmp_path) > 1000:
            with open(tmp_path, "rb") as f:
                return f.read()
    except Exception:
        return None
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
    return None


def _setup_project_with_customer(tag: str, initial_request: str):
    uid = uuid.uuid4().hex[:6]
    f_tok = _reg_and_token(f"mm_free_{tag}_{uid}@briefready-v5.com", f"MM Freelancer {tag}", "freelancer")
    c_tok = _reg_and_token(f"mm_cust_{tag}_{uid}@briefready-v5.com", f"MM Customer {tag}", "customer")
    fh = {"Authorization": f"Bearer {f_tok}"}
    ch = {"Authorization": f"Bearer {c_tok}"}

    p = client.post(
        "/api/projects",
        headers=fh,
        json={
            "title": f"Multimodal {tag} {uid}",
            "customer_name": f"MM Customer {tag}",
            "customer_email": f"mm_cust_{tag}_{uid}@briefready-v5.com",
            "category": "auto",
            "initial_request": initial_request,
            "analyse_immediately": True,
        },
    )
    assert p.status_code == 201, p.text
    pid = p.json()["project"]["id"]

    inv = client.post(
        f"/api/projects/{pid}/invitations",
        headers=fh,
        json={"recipient_email": f"mm_cust_{tag}_{uid}@briefready-v5.com", "recipient_name": f"MM Customer {tag}"},
    )
    assert inv.status_code == 201, inv.text
    token = inv.json()["token"]
    acc = client.post(
        f"/api/invitations/{token}/accept",
        headers=ch,
        json={"email": f"mm_cust_{tag}_{uid}@briefready-v5.com", "full_name": f"MM Customer {tag}"},
    )
    assert acc.status_code == 200, acc.text

    return pid, fh, ch


# ---------------------------------------------------------------------------
# 1. Readiness endpoint exposes honest multimodal status
# ---------------------------------------------------------------------------
def test_ready_endpoint_reports_multimodal_capabilities():
    r = client.get("/api/ready")
    assert r.status_code == 200
    body = r.json()
    assert "multimodal" in body
    mm = body["multimodal"]
    assert mm["ocr_ready"] is True
    assert mm["whisper_audio_ready"] is True
    assert mm["url_extraction_ssrf_protected"] is True


# ---------------------------------------------------------------------------
# 2. SSRF URL Protection & Safe Public URL Extraction
# ---------------------------------------------------------------------------
def test_ssrf_url_validator_blocks_private_and_local_targets():
    blocked_urls = [
        "http://127.0.0.1:8000/api/health",
        "http://localhost:5173/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/admin",
        "http://192.168.1.1/router",
        "file:///C:/Windows/win.ini",
        "ftp://example.com/file.txt",
        "http://user:pass@example.com/secret",
    ]
    for bad in blocked_urls:
        with pytest.raises(HTTPException) as exc_info:
            validate_safe_external_url(bad)
        assert exc_info.value.status_code == 400, f"SSRF URL should have returned 400: {bad}"


def test_url_extraction_parses_accessible_html_and_flags_errors_honestly():
    html_doc = (
        "<html><head><title>Bean & Bloom Reference Menu</title></head>"
        "<body><main><h1>Artisan Coffee Menu</h1>"
        "<p>Customers can browse seasonal lattes and book a window table online.</p>"
        "<script>var secret = 1;</script></main></body></html>"
    )
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.headers = {"content-type": "text/html; charset=utf-8"}
    fake_resp.encoding = "utf-8"
    fake_resp.content = html_doc.encode("utf-8")

    fake_client = AsyncMock()
    fake_client.get = AsyncMock(return_value=fake_resp)
    fake_client.__aenter__ = AsyncMock(return_value=fake_client)
    fake_client.__aexit__ = AsyncMock(return_value=None)

    with patch("app.ai.agents.document_agent.validate_safe_external_url", return_value="https://example.org/cafe-reference"):
        with patch("app.ai.agents.document_agent.httpx.AsyncClient", return_value=fake_client):
            res = asyncio.run(extract_url_content_async("https://example.org/cafe-reference"))

    assert res.extraction_status == "url_extracted"
    assert "Bean & Bloom Reference Menu" in res.content_text
    assert "seasonal lattes" in res.content_text
    assert "var secret" not in res.content_text

    # Inaccessible 404 URL must fail honestly — NEVER claim analysed
    fake_404 = MagicMock()
    fake_404.status_code = 404
    fake_404.headers = {"content-type": "text/html"}
    fake_404.content = b"Not Found"
    fake_client_404 = AsyncMock()
    fake_client_404.get = AsyncMock(return_value=fake_404)
    fake_client_404.__aenter__ = AsyncMock(return_value=fake_client_404)
    fake_client_404.__aexit__ = AsyncMock(return_value=None)

    with patch("app.ai.agents.document_agent.validate_safe_external_url", return_value="https://example.org/missing-page"):
        with patch("app.ai.agents.document_agent.httpx.AsyncClient", return_value=fake_client_404):
            err_res = asyncio.run(extract_url_content_async("https://example.org/missing-page"))
    assert err_res.extraction_status == "error"
    assert err_res.content_text == ""
    assert any("404" in w for w in err_res.warnings)


# ---------------------------------------------------------------------------
# 3. Genuine RapidOCR on WhatsApp Screenshot PNG + PDF + DOCX
# ---------------------------------------------------------------------------
def test_whatsapp_screenshot_ocr_and_multimodal_pipeline():
    png_bytes = _make_whatsapp_screenshot_png([
        "Hi, please add a dark mode toggle for the app.",
        "We also need a 48 hour turnaround for revisions.",
    ])
    res = asyncio.run(
        extract_multimodal_source_async(
            filename="whatsapp_client_chat.png",
            raw_bytes=png_bytes,
            source_kind="whatsapp_screenshot",
            allow_vision=False,
        )
    )
    assert res.extraction_status in ("ocr_verified", "vision_verified"), res
    lowered = res.content_text.lower()
    assert "dark mode" in lowered, f"RapidOCR failed to read dark mode from screenshot: {res.content_text}"
    assert "48" in lowered or "turnaround" in lowered, f"RapidOCR missed second line: {res.content_text}"


def test_pdf_and_docx_real_extraction():
    pdf_bytes = _make_two_page_pdf()
    pdf_res = asyncio.run(extract_multimodal_source_async(filename="brief_specs.pdf", raw_bytes=pdf_bytes))
    assert pdf_res.extraction_status == "ok"
    assert pdf_res.page_count == 2
    assert any(c.page_number == 2 and "4K 60fps MP4" in c.content for c in pdf_res.chunks)

    docx_bytes = _make_docx_bytes()
    docx_res = asyncio.run(extract_multimodal_source_async(filename="addendum.docx", raw_bytes=docx_bytes))
    assert docx_res.extraction_status == "ok"
    assert "Spanish subtitles" in docx_res.content_text
    assert "YouTube Intro Bumper" in docx_res.content_text


# ---------------------------------------------------------------------------
# 4. Real Local Whisper Audio Transcription + Consent Enforcement + Honest Silent Audio
# ---------------------------------------------------------------------------
def test_whisper_audio_transcription_real_speech_and_honest_silence():
    # Silent WAV must NOT fabricate a transcript
    silent_wav = _make_silent_wav_bytes(1.2)
    silent_res = transcribe_audio_bytes(silent_wav, "empty_memo.wav")
    assert silent_res.extraction_status in ("warning", "error")
    assert silent_res.content_text == ""
    assert silent_res.warnings

    # Spoken English WAV via Windows SAPI -> real faster-whisper transcription with timestamps!
    spoken_wav = _make_spoken_wav_bytes(
        "Hello, please deliver a modern bakery website with an online cake order form."
    )
    if spoken_wav is not None:
        tr = transcribe_audio_bytes(spoken_wav, "client_voicenote.wav")
        assert tr.extraction_status == "audio_transcribed", tr
        assert len(tr.audio_timestamps) >= 1
        assert "[" in tr.content_text and "]" in tr.content_text
        low = tr.content_text.lower()
        assert any(k in low for k in ("bakery", "website", "cake", "order", "modern")), tr.content_text


def test_audio_upload_requires_explicit_consent():
    pid, fh, _ = _setup_project_with_customer("audio_consent", "Need a portfolio site with gallery.")
    wav_bytes = _make_silent_wav_bytes(0.8)

    # Missing audio_consent must be rejected with 400
    r_no_consent = client.post(
        f"/api/projects/{pid}/sources",
        headers=fh,
        data={"title": "Voice Note", "source_kind": "audio", "audio_consent": "false"},
        files={"file": ("voice_note.wav", wav_bytes, "audio/wav")},
    )
    assert r_no_consent.status_code == 400
    assert "consent" in r_no_consent.text.lower()


# ---------------------------------------------------------------------------
# 5. End-to-End Multi-Source Upload, EvidenceTrace Attribution, Cross-Source Conflict,
#    Customer Upload, Source Removal & Cross-Project Security Isolation
# ---------------------------------------------------------------------------
def test_multisource_evidencetrace_attribution_conflict_and_security():
    initial_req = (
        "Hi, I need a modern cafe website where customers can browse the menu and reserve tables online. "
        "Please do not include online payments in phase 1."
    )
    pid, fh, ch = _setup_project_with_customer("multisrc", initial_req)

    # 1. Freelancer uploads WhatsApp screenshot contradicting "no online payments" + adding catering form
    wa_png = _make_whatsapp_screenshot_png([
        "Update from WhatsApp: Please add a catering inquiry form.",
        "Also we changed our mind and want Stripe online payments enabled.",
    ])
    r_wa = client.post(
        f"/api/projects/{pid}/sources",
        headers=fh,
        data={"title": "WhatsApp Follow-up", "source_kind": "whatsapp_screenshot", "allow_vision": "false"},
        files={"file": ("whatsapp_followup.png", wa_png, "image/png")},
    )
    assert r_wa.status_code == 201, r_wa.text
    wa_doc = r_wa.json()
    assert wa_doc["source_code"] == "SRC-002"
    assert wa_doc["extraction_status"] in ("ocr_verified", "vision_verified")

    # 2. Customer uploads a 2-page PDF in Customer Portal
    pdf_bytes = _make_two_page_pdf()
    r_pdf = client.post(
        f"/api/projects/{pid}/sources",
        headers=ch,
        data={"title": "Customer Spec PDF", "source_kind": "document"},
        files={"file": ("customer_specs.pdf", pdf_bytes, "application/pdf")},
    )
    assert r_pdf.status_code == 201, r_pdf.text
    pdf_doc = r_pdf.json()
    assert pdf_doc["source_code"] == "SRC-003"

    # 3. Freelancer attempts to add a private SSRF URL -> rejected 400
    r_ssrf = client.post(
        f"/api/projects/{pid}/sources",
        headers=fh,
        data={"title": "Local Metadata", "source_kind": "url", "source_url": "http://127.0.0.1:8000/api/health"},
    )
    assert r_ssrf.status_code == 400

    # 4. Unsupported executable file -> rejected 400
    r_bad_file = client.post(
        f"/api/projects/{pid}/sources",
        headers=fh,
        data={"title": "Bad Binary"},
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
    )
    assert r_bad_file.status_code == 400

    # 5. Re-run analysis across all combined sources (deterministic + NLI without waiting on external LLM)
    r_an = client.post(f"/api/projects/{pid}/analyse", headers=fh)
    assert r_an.status_code == 200, r_an.text

    proj = client.get(f"/api/projects/{pid}", headers=fh).json()
    # Original SRC-001 MUST remain completely unmodified!
    src1 = next(s for s in proj["sources"] if s["source_code"] == "SRC-001")
    assert src1["content_text"] == initial_req

    # Verify requirements carry accurate source attribution (source_id + source_title)
    reqs = proj["requirements"]
    assert len(reqs) >= 2
    assert all(r["source_id"].startswith("SRC-") for r in reqs)
    # At least one requirement attributed to SRC-001 AND at least one attributed to a supporting source (SRC-002 or SRC-003)
    attributed_codes = {r["source_id"] for r in reqs}
    assert "SRC-001" in attributed_codes
    assert len(attributed_codes) >= 2, f"Expected requirements attributed across multiple sources, got {attributed_codes}"

    # 6. Permission checks on DELETE source:
    #    - SRC-001 cannot be deleted
    r_del_primary = client.delete(f"/api/projects/{pid}/sources/{src1['id']}", headers=fh)
    assert r_del_primary.status_code == 400

    #    - Customer CANNOT delete freelancer's source (SRC-002)
    r_cust_del_f = client.delete(f"/api/projects/{pid}/sources/{wa_doc['id']}", headers=ch)
    assert r_cust_del_f.status_code == 403

    #    - Unrelated user CANNOT upload or delete on this project
    other_tok = _reg_and_token(f"mm_intruder_{uuid.uuid4().hex[:6]}@briefready-v5.com", "Intruder", "freelancer")
    oh = {"Authorization": f"Bearer {other_tok}"}
    r_intruder_add = client.post(
        f"/api/projects/{pid}/sources",
        headers=oh,
        data={"title": "Unauthorized", "content_text": "Should fail"},
    )
    assert r_intruder_add.status_code == 403
    r_intruder_del = client.delete(f"/api/projects/{pid}/sources/{pdf_doc['id']}", headers=oh)
    assert r_intruder_del.status_code == 403

    #    - Customer CAN delete their own uploaded source (SRC-003)
    r_cust_del_own = client.delete(f"/api/projects/{pid}/sources/{pdf_doc['id']}", headers=ch)
    assert r_cust_del_own.status_code == 200
    assert r_cust_del_own.json()["source_code"] == "SRC-003"


# ---------------------------------------------------------------------------
# 6. Guest Transient Multimodal Extraction (Workflow A — No Account Required)
# ---------------------------------------------------------------------------
def test_guest_transient_multimodal_extract_endpoint():
    docx_bytes = _make_docx_bytes()
    r = client.post(
        "/api/analyse/extract-source",
        data={"title": "Guest Addendum", "source_kind": "document"},
        files={"file": ("guest_addendum.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["extraction_status"] == "ok"
    assert "Spanish subtitles" in body["content_text"]

    # Guest SSRF URL must also be blocked
    r_ssrf = client.post(
        "/api/analyse/extract-source",
        data={"source_url": "http://localhost:8000/api/ready", "source_kind": "url"},
    )
    assert r_ssrf.status_code == 400
