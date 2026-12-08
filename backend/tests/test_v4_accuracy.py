"""BriefReady V4 — Accuracy Correction, Source Grounding, Negation Taxonomy & Bounded Critic Tests."""

from __future__ import annotations

import asyncio

from app.ai.agents.critic_agent import run_independent_critic_and_correction
from app.ai.agents.decision_state_agent import DecisionStateTracker
from app.ai.agents.planning_agent import generate_suggested_plan
from app.ai.agents.source_segments import build_source_segments, ground_quote_to_source
from app.ai.orchestrator import orchestrator
from app.models.entities import Requirement
from app.schemas.contracts import RequirementOut


def _run(coro):
    return asyncio.run(coro)


def test_v4_exact_backend_source_segment_grounding():
    """Paraphrased LLM hints must resolve to exact verbatim stored source spans — never paraphrased text."""
    text = (
        "Build a multi-specialty clinic portal with doctor scheduling. "
        "Patients must be able to upload referral PDFs securely. "
        "Launch by May 25, 2026."
    )
    segs = build_source_segments(text, source_id="SRC-001")
    assert len(segs) == 3

    # Paraphrased LLM quote citing SEG-002 -> backend returns exact substring from original_text!
    grounded = ground_quote_to_source(
        original_text=text,
        segments=segs,
        segment_id="SEG-002",
        quote_hint="secure referral PDF upload for patients",
        claim_title="Referral PDF upload",
    )
    assert grounded.exact_verified is True
    assert grounded.quote is not None
    assert text[grounded.start : grounded.end] == grounded.quote
    assert grounded.quote in text

    # Completely fabricated claim -> ungrounded, NEVER fabricates a quote!
    fake = ground_quote_to_source(
        original_text=text,
        segments=segs,
        segment_id="SEG-001",
        quote_hint="blockchain cryptocurrency wallet integration",
        claim_title="Crypto wallet",
    )
    assert fake.exact_verified is False
    assert fake.quote is None


def test_v4_causal_reinforcing_exclusion_not_contradiction():
    """V3-02 fix: 'We do not need online payments because users pay at reception' is NOT a conflict."""
    text = (
        "Build a website for our fitness gym where members can browse trainer schedules and book classes. "
        "We do not need online payments because users pay at the gym reception."
    )
    res = _run(orchestrator.run_analysis(text, allow_llm=False))
    assert len(res.conflicts) == 0, f"Causal exclusion reinforcement must NOT trigger a conflict: {res.conflicts}"
    assert any(r.requirement_type == "negative_constraint" and "payment" in r.title.lower() for r in res.requirements)
    deliv_blob = " ".join(d.text.lower() for d in res.brief.deliverables_checklist)
    assert "payment" not in deliv_blob


def test_v4_unresolved_contradiction_blocked_from_confirmed_deliverables():
    """V3-12 fix: 'Integrate Stripe, but online payment is not required' must block payment from deliverables checklist."""
    text = "Build a boutique store website with Stripe integration for checkout, but online payment is not required."
    res = _run(orchestrator.run_analysis(text, allow_llm=False))
    assert len(res.conflicts) >= 1, "Direct Stripe vs no-online-payment contradiction MUST be detected!"
    deliv_blob = " ".join(d.text.lower() for d in res.brief.deliverables_checklist)
    assert "stripe" not in deliv_blob and "payment" not in deliv_blob, (
        f"Unresolved contradictory payment feature must NOT appear in confirmed deliverables: {deliv_blob}"
    )


def test_v4_multi_modifier_quantity_extraction():
    """V3-18 fix: 'Create 6 YouTube technology review videos' must extract 6 YouTube technology review videos."""
    text = "Create 6 YouTube technology review videos and 12 Instagram Reels with subtitles. Budget $1,800."
    res = _run(orchestrator.run_analysis(text, allow_llm=False))
    conf_blob = " ".join(f"{r.title} {r.source_quote or ''}".lower() for r in res.confirmed_requirements)
    assert "6 youtube technology review videos" in conf_blob
    assert "12 instagram reels" in conf_blob


def test_v4_advanced_negation_and_conditional_taxonomy():
    """Verify distinct handling across excluded, future/optional, conditional, extensible & undecided statements."""
    # 1. Optional/future ("may be added after launch") -> unclear, low priority, NOT confirmed deliverable
    r_future = _run(orchestrator.run_analysis("Build a tutor booking site. Payments may be added after launch.", allow_llm=False))
    assert any(r.status == "unclear" and "after launch" in (r.source_quote or "").lower() for r in r_future.requirements)
    assert "payment" not in " ".join(d.text.lower() for d in r_future.brief.deliverables_checklist)

    # 2. Conditional ("required only for premium members") -> unclear conditional rule
    r_cond = _run(orchestrator.run_analysis("Build a club portal. Payments are required only for premium members.", allow_llm=False))
    assert any(r.status == "unclear" and "only for premium members" in (r.source_quote or "").lower() for r in r_cond.requirements)

    # 3. Extensible exclusion ("Initially exclude payments, but keep the architecture extensible") -> negative_constraint + extensible note
    r_ext = _run(orchestrator.run_analysis("Build a clinic portal. Initially exclude payments, but keep the architecture extensible.", allow_llm=False))
    neg_ext = [r for r in r_ext.requirements if r.requirement_type == "negative_constraint"]
    assert neg_ext and "extensible" in neg_ext[0].description.lower()

    # 4. Undecided ("We have not decided whether payments are required") -> unclear, NEVER negative_constraint!
    r_undec = _run(orchestrator.run_analysis("Build a bakery site. We have not decided whether payments are required.", allow_llm=False))
    assert any(r.status == "unclear" and "not decided" in (r.source_quote or "").lower() for r in r_undec.requirements)


def test_v4_complete_bounded_batch_critic_no_silent_truncation():
    """Critic must audit 100% of >20 requirements without silently truncating at 18."""
    text = "Build a modular ERP platform with 25 distinct modules."
    tracker = DecisionStateTracker(original_text=text, sentences=[{"text": text, "start": 0, "end": len(text)}], requirements=[], clarifications=[])
    reqs = [
        RequirementOut(
            id=f"REQ-{i:03d}",
            req_code=f"REQ-{i:03d}",
            title=f"Module capability {i}",
            description=f"Deliver module {i}",
            category="functional",
            requirement_type="functional",
            status="confirmed",
            source_quote="modular ERP platform" if i < 22 else "",
            exact_match_verified=(i < 22),
            semantic_support="supported" if i < 22 else "unsupported",
        )
        for i in range(1, 24)
    ]
    audited, _, _, summary, _ = _run(
        run_independent_critic_and_correction(
            original_text=text,
            requirements=reqs,
            missing_decisions=[],
            questions=[],
            conflicts=[],
            tracker=tracker,
            allow_llm_critic=False,
        )
    )
    assert summary["total_audited_requirements"] == 23
    # Items 22 and 23 (beyond the old V3 [:18] cap!) MUST be caught and downgraded!
    assert audited[21].status == "unclear"
    assert audited[22].status == "unclear"
    assert summary["issues_found_count"] >= 2
    assert summary["corrections_applied_count"] >= 2


def test_v4_honest_effort_estimates_no_arbitrary_priority_days():
    """Section 7: Planning agent must NOT fabricate '1-2 days' or '2-3 days' solely from priority."""
    reqs = [
        Requirement(id="r1", project_id="p1", req_code="REQ-001", title="Doctor scheduling", description="Book doctor slots", category="functional", requirement_type="functional", status="confirmed", priority="high"),
        Requirement(id="r2", project_id="p1", req_code="REQ-002", title="Dark mode toggle", description="Dark theme", category="functional", requirement_type="non_functional", status="confirmed", priority="low"),
    ]
    plan = generate_suggested_plan("website_development", reqs, project_title="City Clinic Portal")
    for t in plan["tasks"]:
        eff = (t.get("estimated_effort") or "").lower()
        assert "effort estimation required" in eff, f"Unexpected fabricated duration: {eff}"
        assert "2–3 days" not in eff and "1–2 days" not in eff
