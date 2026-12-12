"""Regression tests for explicit vs vague deadline extraction, key Brief field extraction
across categories, and clarification-to-brief field synchronization."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.orchestrator import orchestrator
from app.main import app
from app.schemas.contracts import ClarificationItemInput


@pytest.mark.asyncio
async def test_explicit_deadline_and_parameters_across_categories_without_llm():
    cases = [
        (
            "website_development",
            "Build a 4-page accounting firm website. Deadline: June 15, 2026. Budget: $2,500. "
            "Includes 2 rounds of revisions. Client will provide brand logo and copy. "
            "Acceptance criteria: passes mobile layout check and contact form validation.",
            "June 15, 2026",
            "$2,500",
            "2 rounds of revisions",
        ),
        (
            "video_editing",
            "Edit 5 YouTube Shorts with captions and color grading due within 10 business days. "
            "Budget of ₹35,000 INR. Up to 3 revision rounds included. Customer supplies raw footage. "
            "Signed off upon 1080x1920 vertical export review.",
            "10 business days",
            "35,000",
            "3 revision rounds",
        ),
        (
            "mobile_app",
            "Build an inventory barcode scanner iOS/Android app. Launch date is 2026-07-01. "
            "Budget: USD 4,000. 2 revision rounds included. Freelancer handles Play Store submission. "
            "Accepted once offline barcode scan syncs with API.",
            "2026-07-01",
            "4,000",
            "2 revision rounds",
        ),
    ]
    for cat, text, exp_dl, exp_bg, exp_rev in cases:
        res = await orchestrator.run_analysis(request_text=text, explicit_category=cat, allow_llm=False)
        assert exp_dl.lower() in res.brief.deadline.lower(), f"{cat} brief.deadline={res.brief.deadline}"
        assert exp_bg.lower() in res.brief.budget.lower(), f"{cat} brief.budget={res.brief.budget}"
        assert res.brief.responsibilities != "To be confirmed", f"{cat} responsibilities missing"
        assert res.brief.acceptance_criteria != "To be confirmed", f"{cat} acceptance missing"
        combined_constraints = " ".join(c.text for c in res.brief.constraints).lower()
        assert exp_rev.lower() in combined_constraints or exp_rev.lower() in res.brief.acceptance_criteria.lower()


@pytest.mark.asyncio
async def test_vague_deadline_remains_unconfirmed_while_retaining_original_evidence():
    req_text = "Build an e-commerce store with 5 product pages. We need it ASAP and on a reasonable budget."
    res = await orchestrator.run_analysis(request_text=req_text, explicit_category="website_development", allow_llm=False)
    assert res.brief.deadline == "To be confirmed"
    assert res.brief.budget == "To be confirmed"
    unclear_quotes = " ".join((u.source_quote or "") + " " + u.title for u in res.unclear_requirements).lower()
    assert "asap" in unclear_quotes
    assert any("asap" in od.lower() for od in res.brief.open_decisions)


@pytest.mark.asyncio
async def test_clarification_answer_populates_deadline_and_preserves_vague_safety():
    orig = "Need a product launch landing page with hero banner and email signup form."
    initial = await orchestrator.run_analysis(request_text=orig, explicit_category="website_development", allow_llm=False)
    assert initial.brief.deadline == "To be confirmed"

    # Vague / not_sure clarification must NOT populate confirmed deadline
    vague_res = await orchestrator.run_analysis(
        request_text=orig,
        explicit_category="website_development",
        clarifications=[
            ClarificationItemInput(
                question_id="q-deadline-1",
                question="What is your target launch deadline?",
                answer="ASAP",
                answer_type="custom",
            )
        ],
        allow_llm=False,
    )
    assert vague_res.brief.deadline == "To be confirmed"

    # Concrete deadline in clarification MUST populate brief.deadline dynamically!
    concrete_res = await orchestrator.run_analysis(
        request_text=orig,
        explicit_category="website_development",
        clarifications=[
            ClarificationItemInput(
                question_id="q-deadline-2",
                question="What is your target launch deadline?",
                answer="3 weeks from kickoff (May 22, 2026)",
                answer_type="custom",
            ),
            ClarificationItemInput(
                question_id="q-budget-1",
                question="What is your approved budget and revision limit?",
                answer="Budget $1,800 USD",
                answer_type="custom",
            ),
        ],
        allow_llm=False,
    )
    assert "May 22, 2026" in concrete_res.brief.deadline
    assert "3 weeks from kickoff" in concrete_res.brief.deadline
    assert "1,800" in concrete_res.brief.budget


def test_collaborative_clarification_answer_syncs_brief_deadline_in_db():
    with TestClient(app) as client:
        email = f"dl_sync_{uuid.uuid4().hex[:8]}@example.com"
        reg = client.post(
            "/api/auth/register",
            json={"email": email, "full_name": "Deadline Tester", "password": "DeadlineStrongPassword!2026", "role": "freelancer"},
        ).json()
        hdrs = {"Authorization": f"Bearer {reg['access_token']}"}
        created = client.post(
            "/api/projects",
            headers=hdrs,
            json={
                "title": "Deadline Sync Portal",
                "customer_name": "Alex Client",
                "category": "website_development",
                "initial_request": "Build a modern booking site quickly without user login.",
                "analyse_immediately": True,
            },
        )
        assert created.status_code == 201, created.text
        proj = created.json()["project"]
        pid = proj["id"]

        # Answer timeline-related question cleanly and trigger reanalysis
        qs = client.get(f"/api/projects/{pid}/questions", headers=hdrs).json()
        assert qs, f"Expected generated questions, got analysis={created.json().get('analysis')}"
        tl_q = next((q for q in qs if any(k in q["question"].lower() for k in ("deadline", "timeline", "date", "when", "launch", "schedule"))), qs[0])
        ans = client.post(
            f"/api/questions/{tl_q['id']}/answer",
            headers=hdrs,
            json={"answer_type": "custom", "answer_text": "Target delivery deadline: July 18, 2026", "rerun_analysis": True},
        )
        assert ans.status_code == 200, ans.text

        briefs = client.get(f"/api/projects/{pid}/briefs", headers=hdrs).json()
        latest = briefs[-1]
        assert "July 18, 2026" in (latest["content_json"].get("deadline") or "")
        assert "July 18, 2026" in (latest.get("markdown_text") or "")
