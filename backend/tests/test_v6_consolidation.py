"""BriefReady V6 — Final Consolidation, Original Challenge Example & 4-Domain Regression Suite."""

from __future__ import annotations

import re
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

SOFTWARE_JARGON_RE = re.compile(
    r"\b(api|database|backend|frontend|hosting|deployment|authentication|oauth|sql|microservices|ci/cd|kubernetes|docker)\b",
    re.IGNORECASE,
)


def test_v6_01_original_challenge_example_build_modern_website_quickly():
    """Verify the canonical original challenge example 'Build a modern website quickly'."""
    raw = "Build a modern website quickly"
    r = client.post("/api/analyse", json={"request_text": raw})
    assert r.status_code == 200, r.text
    body = r.json()

    # 1. Original wording preserved verbatim
    assert body["original_request"] == raw

    # 2. Ambiguous phrases ('modern', 'quickly') flagged as unclear with exact quotes
    reqs = body["requirements"]
    unclear = [x for x in reqs if x["status"] == "unclear"]
    confirmed = [x for x in reqs if x["status"] == "confirmed"]
    assert len(unclear) >= 1, f"Expected ambiguous phrases flagged unclear, got {reqs}"
    unclear_blob = " ".join(
        f"{x.get('title', '')} {x.get('source_quote', '')} {x.get('uncertainty_reason', '')}"
        for x in unclear
    ).lower()
    assert "modern" in unclear_blob or "quickly" in unclear_blob

    # 3. Every confirmed or unclear requirement MUST have exact verified quote from original text (0 unsupported)
    for req in reqs:
        q = (req.get("source_quote") or "").strip()
        assert req["exact_match_verified"] is True, f"Unverified quote on {req}"
        assert q and q.lower() in raw.lower(), f"Quote '{q}' not found in '{raw}'"

    # 4. Missing decisions surfaced and NO invented dates/budgets/features
    assert len(body["missing_decisions"]) >= 3
    brief = body["brief"]
    assert brief["deadline"] == "To be confirmed"
    assert brief["budget"] == "To be confirmed"
    # Confirmed deliverables checklist must NOT invent unrequested features (e.g., e-commerce, blog, login)
    checklist_text = " ".join(d["item"].lower() for d in brief["deliverables_checklist"])
    for invented in ("payment", "stripe", "blog", "login", "e-commerce", "mobile app"):
        assert invented not in checklist_text, f"Invented deliverable '{invented}' found in {checklist_text}"

    # 5. Relevant clarification questions generated
    assert len(body["clarification_questions"]) >= 3


def test_v6_02_multi_domain_website_video_graphic_marketing():
    """Verify genuine multi-domain handling across website, video editing, graphic design, and digital marketing."""
    cases = [
        (
            "website_development",
            False,
            "Build a boutique hotel website with room showcase gallery and contact form. No online booking payments in phase 1.",
        ),
        (
            "video_editing",
            True,
            "Edit 4 weekly YouTube travel vlogs (10 minutes each) with colour grading, clean subtitles, and 2 revision rounds included.",
        ),
        (
            "graphic_design",
            True,
            "Design a minimalist brand identity poster set, Instagram carousel templates, and print brochure layout for our coffee roastery. Deliver print-ready PDF and source files.",
        ),
        (
            "digital_marketing",
            True,
            "Plan a 3-month Instagram and LinkedIn social media campaign with 12 posts per month, ad copy variations, and monthly analytics reporting. Do not run Google Search Ads.",
        ),
    ]

    for expected_cat, is_creative, req_text in cases:
        r = client.post("/api/analyse", json={"request_text": req_text})
        assert r.status_code == 200, f"{expected_cat}: {r.text}"
        body = r.json()
        assert body["original_request"] == req_text

        # Zero unsupported confirmations across all domains
        for req in body["requirements"]:
            if req["status"] == "confirmed":
                q = (req.get("source_quote") or "").strip()
                assert req["exact_match_verified"] is True
                assert q and q.lower() in req_text.lower()

        # Creative non-software domains must have zero software-engineering jargon in generated questions
        qs = body["clarification_questions"]
        assert len(qs) >= 1
        if is_creative:
            for q in qs:
                combined = f"{q.get('question', '')} {q.get('simple_question', '')}"
                assert not SOFTWARE_JARGON_RE.search(combined), (
                    f"Software jargon leaked into {expected_cat} question: {combined}"
                )


def test_v6_03_health_and_ready_report_v6_and_multimodal():
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["version"] in {"6.0.0", "7.0.0", "8.0.0", "9.0.0"}

    rd = client.get("/api/ready")
    assert rd.status_code == 200
    mm = rd.json()["multimodal"]
    assert mm["ocr_ready"] is True
    assert mm["whisper_audio_ready"] is True
    assert mm["url_extraction_ssrf_protected"] is True
