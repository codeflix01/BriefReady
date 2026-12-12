"""Round 3 Stage A targeted corrections & security hardening regression tests."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.ai.agents.decision_state_agent import DecisionStateTracker
from app.ai.agents.nlp_category_agent import analyze_nlp
from app.ai.orchestrator import orchestrator
from app.config import get_settings
from app.main import app
from app.schemas.contracts import ClarificationItemInput
from app.security.auth import redact_secrets, validate_upload
from app.security.network_guard import resolve_public_hostname, validate_safe_external_url


@pytest.mark.asyncio
async def test_explicit_vs_vague_deadline_and_clarification_sync():
    # 1. Explicit deadline populates brief.deadline
    res_explicit = await orchestrator.run_analysis(
        request_text=(
            "Build a cafe catalog website with mobile responsive pages. "
            "Deliver by July 15, 2026 within budget of $2,500. "
            "Includes 2 rounds of revisions. "
            "Client will provide all product photos. "
            "Acceptance criteria: WCAG AA contrast check passes."
        ),
        allow_llm=False,
    )
    assert res_explicit.brief.deadline != "To be confirmed"
    assert "july 15, 2026" in res_explicit.brief.deadline.lower()
    assert res_explicit.brief.budget != "To be confirmed"
    assert "2,500" in res_explicit.brief.budget
    assert res_explicit.brief.responsibilities != "To be confirmed"
    assert res_explicit.brief.acceptance_criteria != "To be confirmed"
    assert any("2 rounds of revisions" in c.text.lower() for c in res_explicit.brief.constraints)

    # 2. Vague or tentative deadlines must stay To be confirmed
    res_vague = await orchestrator.run_analysis(
        request_text="Need a modern cafe website delivered ASAP, maybe around August 10 if possible.",
        allow_llm=False,
    )
    assert res_vague.brief.deadline == "To be confirmed"
    assert any(r.status == "unclear" and r.category == "timeline" for r in res_vague.requirements)

    # 3. Clarification answer providing explicit deadline updates brief.deadline dynamically
    res_clarified = await orchestrator.run_analysis(
        request_text="Need a website for my cafe to display the menu.",
        clarifications=[
            ClarificationItemInput(
                question_id="dec_timeline_scope",
                question="What is your target launch deadline?",
                answer="Deliver by 2026-08-20",
                answer_type="custom",
            )
        ],
        allow_llm=False,
    )
    assert res_clarified.brief.deadline != "To be confirmed"
    assert "2026-08-20" in res_clarified.brief.deadline


def test_subclause_exclusion_separation():
    text = "Build a yoga studio schedule website, without online payment gateway."
    nlp = analyze_nlp(text)
    tracker = DecisionStateTracker(text, nlp.sentences, [], [])
    assert any("schedule website" in s.lower() for s in tracker.decided_fact_sentences)
    assert any("payment gateway" in s.lower() for s in tracker.exclusion_clauses)
    excluded, _ = tracker.is_topic_excluded("Which payment gateway should we integrate?")
    assert excluded is True


def test_magic_byte_and_docx_zip_guards():
    # Spoofed PDF rejected
    with pytest.raises(HTTPException) as exc1:
        validate_upload("evil.pdf", 20, content=b"<html>not a pdf</html>")
    assert exc1.value.status_code == 400

    # Valid PDF header accepted
    assert validate_upload("ok.pdf", 25, content=b"%PDF-1.7\n1 0 obj\n<<>>\n") == "ok.pdf"

    # Spoofed PNG rejected
    with pytest.raises(HTTPException) as exc2:
        validate_upload("fake.png", 16, content=b"BM00000000000000")
    assert exc2.value.status_code == 400

    # Zip-slip DOCX rejected
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../../etc/passwd", "root:x:0:0")
        zf.writestr("word/document.xml", "<w:document/>")
    raw_docx = buf.getvalue()
    with pytest.raises(HTTPException) as exc3:
        validate_upload("attack.docx", len(raw_docx), content=raw_docx)
    assert exc3.value.status_code == 400


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://127.0.0.1:8000/api/health",
        "http://169.254.169.254/latest/meta-data/",
        "http://100.64.0.1/status",
        "http://0177.0.0.1/",
        "http://0x7f000001/",
        "http://2130706433/",
        "http://[::ffff:127.0.0.1]/",
        "http://internal-service.local/",
        "file:///etc/passwd",
    ],
)
def test_ssrf_blocks_obfuscated_and_internal_targets(bad_url: str):
    with pytest.raises(HTTPException):
        validate_safe_external_url(bad_url)


def test_resolve_public_hostname_allows_public_ip_literal():
    assert resolve_public_hostname("93.184.216.34", 443) == ["93.184.216.34"]


def test_csrf_cookie_origin_enforcement_and_secret_redaction():
    client = TestClient(app)
    resp = client.post(
        "/api/auth/logout",
        cookies={"briefready_session": "dummy.cookie.token"},
        headers={"Origin": "https://evil-attacker.example"},
    )
    assert resp.status_code == 403
    assert "csrf" in resp.json()["detail"].lower()

    scrubbed = redact_secrets(
        "Failed calling gsk_abcdef1234567890 with AIzaSyDummyKeyValue12345 on postgresql://user:supersecret@db.host/app"
    )
    assert "gsk_abcdef" not in scrubbed
    assert "AIzaSyDummy" not in scrubbed
    assert "supersecret" not in scrubbed
    assert "[REDACTED_KEY]" in scrubbed
    assert "[REDACTED_DB_PASS]" in scrubbed


def test_jwt_previous_secrets_rotation_config(monkeypatch):
    monkeypatch.setenv("JWT_PREVIOUS_SECRETS", "old-rotation-secret-1, old-rotation-secret-2")
    get_settings.cache_clear()
    try:
        cfg = get_settings()
        assert cfg.secret_key in cfg.jwt_verification_secrets
        assert "old-rotation-secret-1" in cfg.jwt_verification_secrets
        assert "old-rotation-secret-2" in cfg.jwt_verification_secrets
    finally:
        get_settings.cache_clear()


def test_public_ui_branding_cleaned():
    repo_root = Path(__file__).resolve().parents[2]
    landing_tsx = (repo_root / "frontend" / "src" / "pages" / "LandingReviewPage.tsx").read_text(encoding="utf-8")
    workspace_tsx = (repo_root / "frontend" / "src" / "pages" / "ProjectWorkspacePage.tsx").read_text(encoding="utf-8")
    assert "Team Pookie" not in landing_tsx
    assert "BriefReady V2" not in landing_tsx
    assert "Round 3 Assurance" not in workspace_tsx
    assert "Team Pookie" not in (app.description or "")


def test_or_compound_exclusion_evidencetrace_and_budget_punctuation():
    from app.ai.agents.brief_agent import generate_project_brief
    from app.ai.agents.evidencetrace_agent import verify_single_requirement
    from app.schemas.contracts import RequirementOut

    src = (
        "Build a dental clinic booking website. Budget is $4,200, firm launch deadline March 20, 2027. "
        "Do NOT include online payment checkout or insurance billing."
    )
    nlp = analyze_nlp(src)
    assert any(b["quote"] == "$4,200" for b in nlp.budgets)
    assert any("insurance billing" in n["negated_subject"].lower() for n in nlp.negations)

    # Simulate LLM splitting "or insurance billing" as a separate negative_constraint beyond 35 chars from "Do NOT"
    split_excl = RequirementOut(
        id="req_excl_2",
        title="Insurance billing excluded",
        description="Customer excluded insurance billing.",
        category="constraints",
        requirement_type="negative_constraint",
        status="confirmed",
        source_quote="or insurance billing",
    )
    verified = verify_single_requirement(split_excl, src, use_neural_nli=False)
    assert verified.status == "confirmed", f"Unexpected downgrade: {verified.uncertainty_reason}"

    budget_req = RequirementOut(
        id="req_budget",
        title="Stated budget: $4,200,",
        description="Budget $4,200",
        category="budget",
        requirement_type="budget",
        status="confirmed",
        source_quote="Budget is $4,200,",
        exact_match_verified=True,
    )
    brief = generate_project_brief("Clinic Booking", "website_development", [verified, budget_req], [], [], [])
    assert not brief.budget.endswith(",")
    assert not brief.budget.endswith(".")
