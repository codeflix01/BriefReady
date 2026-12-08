"""BriefReady V5 — Final Independent Audit Critical Corrections Test Suite (Sections 1-15)."""

from __future__ import annotations

import asyncio
import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ai.agents.alignai_agent import (
    NO_ORIGINAL_EVIDENCE_MSG,
    _build_participant_document_and_segments,
    _find_original_evidence,
    _ground_participant_quote,
    run_dual_perspective_alignment,
)
from app.ai.agents.critic_agent import run_independent_critic_and_correction
from app.ai.agents.decision_state_agent import DecisionStateTracker
from app.ai.orchestrator import orchestrator
from app.database import SessionLocal
from app.main import app, validate_production_secrets
from app.models.entities import (
    AlignmentRun,
    BriefVersion,
    Notification,
    PerspectiveSubmission,
    Project,
    ProjectEmbedding,
    Requirement,
    SourceDocument,
    Task,
)
from app.schemas.contracts import RequirementOut

client = TestClient(app)


def _run(coro):
    return asyncio.run(coro)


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


def _setup_shared_project(suffix: str, raw_request: str):
    f_tok = _reg_and_token(f"v5_free_{suffix}@briefready-v5.com", f"V5 Freelancer {suffix}", "freelancer")
    fh = {"Authorization": f"Bearer {f_tok}"}

    p = client.post(
        "/api/projects",
        headers=fh,
        json={"title": f"V5 Project {suffix}", "initial_request": raw_request, "allow_llm": False},
    )
    assert p.status_code == 201, p.text
    pid = p.json()["project"]["id"]

    inv = client.post(
        f"/api/projects/{pid}/invitations",
        headers=fh,
        json={"recipient_email": f"v5_cust_{suffix}@briefready-v5.com", "recipient_name": f"V5 Customer {suffix}"},
    )
    assert inv.status_code == 201, inv.text
    raw_tok = inv.json()["token"]

    acc = client.post(
        f"/api/invitations/{raw_tok}/accept",
        json={
            "email": f"v5_cust_{suffix}@briefready-v5.com",
            "full_name": f"V5 Customer {suffix}",
            "password": "StrongPassword123!",
        },
    )
    assert acc.status_code == 200, acc.text
    c_tok = acc.json().get("access_token") or acc.json().get("session", {}).get("access_token") or _reg_and_token(
        f"v5_cust_{suffix}@briefready-v5.com", f"V5 Customer {suffix}", "customer"
    )
    ch = {"Authorization": f"Bearer {c_tok}"}
    return pid, fh, ch


# ---------------------------------------------------------------------------
# Section 1: Fix the Three Remaining Live Accuracy Failures
# ---------------------------------------------------------------------------
def test_v5_01_industrial_iot_no_generic_development_conflict():
    """V3-04 fix: Generic shared word 'development' must NEVER cause a false contradiction."""
    text = (
        "Build an industrial vibration monitoring dashboard for 12 factory motors. "
        "It must ingest sensor readings, display live health status, and send threshold alerts when vibration spikes. "
        "No mobile app needed."
    )
    res = _run(orchestrator.run_analysis(text, allow_llm=False))
    assert len(res.conflicts) == 0, f"Unexpected false conflict on Industrial IoT: {res.conflicts}"
    assert any(r.requirement_type == "negative_constraint" and "mobile" in r.title.lower() for r in res.requirements)

    # Also test direct conflict_agent behavior when LLM titles both items with 'Development'
    from app.ai.agents.conflict_agent import detect_conflicts
    from app.ai.agents.nlp_category_agent import analyze_nlp

    nlp = analyze_nlp(text)
    synthetic_reqs = [
        RequirementOut(
            id="REQ-001", req_code="REQ-001", title="Vibration Monitoring Dashboard Development",
            description="Dashboard", category="deliverables", requirement_type="deliverable",
            status="confirmed", source_quote="industrial vibration monitoring dashboard",
            source_start=9, source_end=48, exact_match_verified=True, semantic_support="supported",
        ),
        RequirementOut(
            id="REQ-002", req_code="REQ-002", title="No Mobile App Development",
            description="Excluded", category="constraints", requirement_type="negative_constraint",
            status="confirmed", source_quote="No mobile app needed.",
            source_start=text.index("No mobile"), source_end=len(text), exact_match_verified=True, semantic_support="supported",
        ),
    ]
    confs = detect_conflicts(text, nlp, synthetic_reqs)
    assert len(confs) == 0, f"Generic 'development' overlap falsely triggered conflict: {confs}"


def test_v5_02_fintech_portal_no_public_signup_conflict():
    """V3-07 fix: 'portal' in B2B vendor onboarding portal must NOT conflict with 'No public customer signup'."""
    text = (
        "Develop a B2B vendor onboarding portal with document upload, KYC verification status tracking, "
        "and role-based access for compliance officers. No public customer signup."
    )
    res = _run(orchestrator.run_analysis(text, allow_llm=False))
    assert len(res.conflicts) == 0, f"Portal vs public signup falsely triggered conflict: {res.conflicts}"
    assert any(r.requirement_type == "negative_constraint" and "signup" in r.title.lower() for r in res.requirements)


def test_v5_03_stripe_contradiction_preserves_atomic_store_website():
    """V4-33 fix: Contradictory Stripe/payment clause must NOT discard independently valid 'boutique store website'."""
    text = "Build a boutique store website with Stripe integration for checkout, but online payment is not required."
    res = _run(orchestrator.run_analysis(text, allow_llm=False))
    assert len(res.conflicts) >= 1, "Stripe vs no-online-payment contradiction MUST be detected!"
    deliv_blob = " ".join(d.text.lower() for d in res.brief.deliverables_checklist)
    assert "stripe" not in deliv_blob and "payment" not in deliv_blob, f"Conflicting payment leaked: {deliv_blob}"
    assert "boutique store website" in deliv_blob or "store website" in deliv_blob, (
        f"Valid atomic core deliverable 'boutique store website' was wrongly discarded! Checklist: {deliv_blob}"
    )


# ---------------------------------------------------------------------------
# Section 2 & 3: AlignAI Exact Evidence & Original Evidence Attribution
# ---------------------------------------------------------------------------
def test_v5_04_alignai_exact_participant_grounding_no_180_fallback():
    """Ungrounded participant claims MUST return None — NEVER substitute full_text[:180]."""
    sub = PerspectiveSubmission(
        id="sub-c-1", project_id="p1", user_id="u1", author_name="Alice", role="customer", version_number=2,
        status="submitted",
        responses_json={"core": "We want an online booking calendar with email confirmations."},
        freeform_summary="No SMS notifications needed.",
    )
    full_text, segs, _ = _build_participant_document_and_segments(sub, "CSEG")
    assert len(segs) >= 2

    # Exact grounded span
    q_ok, meta_ok = _ground_participant_quote(
        full_text, segs, sub, "CSEG-001", "online booking calendar", "Booking Calendar"
    )
    assert q_ok is not None and full_text[meta_ok["start"] : meta_ok["end"]] == q_ok
    assert meta_ok["submission_id"] == "sub-c-1" and meta_ok["submission_version"] == 2
    assert meta_ok["exact_verified"] is True

    # Fabricated claim -> MUST return (None, None), NEVER full_text[:180]!
    q_fake, meta_fake = _ground_participant_quote(
        full_text, segs, sub, "CSEG-001", "quantum blockchain loyalty tokens", "Blockchain Loyalty"
    )
    assert q_fake is None and meta_fake is None


def test_v5_05_alignai_original_evidence_no_misleading_fallback():
    """Section 3: Unrelated findings MUST return exact missing-evidence notice — NEVER sources[0][:180]."""
    src = SourceDocument(
        id="src-1", project_id="proj-1", source_code="SRC-001", source_type="text", title="Request",
        content_text="Build a minimalist pottery studio showcase website with workshop gallery and contact form.",
        visibility="shared",
    )
    req_id, quote, src_code, meta = _find_original_evidence(
        topic_blob="Cryptocurrency wallet staking rewards and hardware cold storage",
        requirements=[],
        sources=[src],
        project_id="proj-1",
    )
    assert req_id is None
    assert src_code is None
    assert meta is None
    assert quote == NO_ORIGINAL_EVIDENCE_MSG


# ---------------------------------------------------------------------------
# Section 4: Mediator Privacy Leakage Regression Test
# ---------------------------------------------------------------------------
def test_v5_06_mediator_zero_private_note_leakage_regression():
    """Confidential freelancer-only note MUST NEVER leak through shared mediation, findings, exports, or customer endpoints."""
    secret = "CONFIDENTIAL_FREELANCER_MARGIN_9981_XRAY_NEVER_EXPOSE"
    pid, fh, ch = _setup_shared_project(
        "privacy",
        "Build a fitness gym website with class schedule and trainer profiles. Launch by June 15, 2026.",
    )

    # Freelancer stores unique confidential private note
    pn = client.post(
        f"/api/projects/{pid}/comments",
        headers=fh,
        json={"content": f"Internal cost note: {secret} — buffer 35% margin on Stripe if client insists.", "comment_type": "private_note", "visibility": "freelancer_only"},
    )
    assert pn.status_code == 201, pn.text
    assert pn.json()["visibility"] == "freelancer_only"

    # Both parties submit conflicting perspectives to create an AlignAI finding
    r_f = client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=fh,
        json={"responses": {"scope": "Offline reception payments only; no online Stripe checkout."}, "submit": True, "allow_llm": False},
    )
    assert r_f.status_code == 201
    r_c = client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=ch,
        json={"responses": {"scope": "Members must pay online via Stripe checkout."}, "submit": True, "allow_llm": False},
    )
    assert r_c.status_code == 201

    st_f = client.get(f"/api/projects/{pid}/alignai", headers=fh).json()
    finding_id = st_f["latest_alignment_run"]["findings"][0]["id"]

    # 1. Freelancer triggers SHARED mediation (persisted onto shared finding) -> MUST NOT include private secret!
    med_shared = client.post(
        f"/api/projects/{pid}/alignai/findings/{finding_id}/mediate?allow_llm=false&private_only=false",
        headers=fh,
    )
    assert med_shared.status_code == 200, med_shared.text
    assert secret not in med_shared.text
    assert med_shared.json()["visibility"] == "shared"

    # 2. Freelancer triggers PRIVATE mediation -> allowed for freelancer, NEVER persisted to shared finding!
    med_priv = client.post(
        f"/api/projects/{pid}/alignai/findings/{finding_id}/mediate?allow_llm=false&private_only=true",
        headers=fh,
    )
    assert med_priv.status_code == 200
    assert med_priv.json()["visibility"] == "freelancer_only"

    # 3. Customer attempting private_only=true mediation -> 403 Forbidden!
    med_cust_priv = client.post(
        f"/api/projects/{pid}/alignai/findings/{finding_id}/mediate?allow_llm=false&private_only=true",
        headers=ch,
    )
    assert med_cust_priv.status_code == 403

    # 4. Verify secret is ABSENT from EVERY customer-visible endpoint!
    for url in [
        f"/api/projects/{pid}/alignai",
        f"/api/projects/{pid}",
        f"/api/projects/{pid}/comments",
        f"/api/projects/{pid}/sources",
        "/api/notifications",
    ]:
        resp = client.get(url, headers=ch)
        assert resp.status_code == 200, f"GET {url} failed: {resp.text}"
        assert secret not in resp.text, f"PRIVACY LEAK DETECTED on {url}!"


# ---------------------------------------------------------------------------
# Sections 5, 6, 7: Idempotent Approval, Stale Runs & Structured Sync
# ---------------------------------------------------------------------------
def test_v5_07_resolution_approval_idempotent_replay_and_conflict_guards():
    """Repeated mutual approval MUST be idempotent (zero duplicate briefs/text/notifications/memory) & block rejected/competing approvals."""
    pid, fh, ch = _setup_shared_project(
        "idemp",
        "Build a cafe website with menu and table reservations. No online payments.",
    )
    # Approve Brief v1 first so mutual resolution triggers Revised Draft creation
    proj_det = client.get(f"/api/projects/{pid}", headers=fh).json()
    b1_id = proj_det["briefs"][0]["id"]
    assert client.post(f"/api/briefs/{b1_id}/approve", headers=fh, json={"note": "OK"}).status_code == 200
    assert client.post(f"/api/briefs/{b1_id}/approve", headers=ch, json={"note": "OK"}).status_code == 200

    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=fh,
        json={"responses": {"booking": "Table bookings require manual staff approval."}, "submit": True, "allow_llm": False},
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=ch,
        json={"responses": {"booking": "Table bookings should be instant confirmation automatically."}, "submit": True, "allow_llm": False},
    )
    st = client.get(f"/api/projects/{pid}/alignai", headers=fh).json()
    fid = st["latest_alignment_run"]["findings"][0]["id"]

    # Propose TWO competing resolutions on the same finding
    r1 = client.post(
        f"/api/projects/{pid}/alignai/findings/{fid}/resolutions",
        headers=fh,
        json={"resolution_type": "revised_wording", "proposed_text": "Use manual staff approval queue for Phase 1 table reservations."},
    )
    r2 = client.post(
        f"/api/projects/{pid}/alignai/findings/{fid}/resolutions",
        headers=ch,
        json={"resolution_type": "revised_wording", "proposed_text": "Use instant automatic table confirmation with 20-seat cap."},
    )
    assert r1.status_code == 201 and r2.status_code == 201
    res1_id, res2_id = r1.json()["id"], r2.json()["id"]

    # First mutual approval on r1
    a1 = client.post(f"/api/projects/{pid}/alignai/resolutions/{res1_id}/approve", headers=ch, json={"approve": True})
    assert a1.status_code == 200 and a1.json()["mutually_approved"] is True
    assert a1.json()["already_applied"] is False

    # Snapshot DB counts after first mutual approval
    with SessionLocal() as db:
        bv_count_1 = db.query(BriefVersion).filter(BriefVersion.project_id == pid).count()
        notif_count_1 = db.query(Notification).filter(Notification.project_id == pid).count()
        mem_count_1 = db.query(ProjectEmbedding).filter(
            ProjectEmbedding.project_id == pid, ProjectEmbedding.record_type == "alignment_resolution"
        ).count()
        latest_md_1 = db.query(BriefVersion).filter(BriefVersion.project_id == pid).order_by(BriefVersion.version_number.desc()).first().markdown_text

    # Replay approval 3 times by both roles -> MUST NOT mutate DB!
    for hdrs in (ch, fh, ch):
        replay = client.post(f"/api/projects/{pid}/alignai/resolutions/{res1_id}/approve", headers=hdrs, json={"approve": True})
        assert replay.status_code == 200
        assert replay.json()["already_applied"] is True
        assert replay.json()["idempotent_replay"] is True

    with SessionLocal() as db:
        assert db.query(BriefVersion).filter(BriefVersion.project_id == pid).count() == bv_count_1
        assert db.query(Notification).filter(Notification.project_id == pid).count() == notif_count_1
        assert db.query(ProjectEmbedding).filter(
            ProjectEmbedding.project_id == pid, ProjectEmbedding.record_type == "alignment_resolution"
        ).count() == mem_count_1
        latest_md_2 = db.query(BriefVersion).filter(BriefVersion.project_id == pid).order_by(BriefVersion.version_number.desc()).first().markdown_text
        assert latest_md_2 == latest_md_1

    # Competing resolution r2 was superseded -> attempting to approve MUST return 409 Conflict!
    a2 = client.post(f"/api/projects/{pid}/alignai/resolutions/{res2_id}/approve", headers=fh, json={"approve": True})
    assert a2.status_code == 409


def test_v5_08_stale_perspective_versions_and_historical_preservation():
    """Submitting newer perspective v2 marks prior run stale, supersedes old pending resolutions, preserves history."""
    pid, fh, ch = _setup_shared_project(
        "stale",
        "Build a portfolio website with gallery and contact form.",
    )
    client.post(f"/api/projects/{pid}/alignai/perspective", headers=fh, json={"responses": {"rev": "Includes 2 revision rounds."}, "submit": True, "allow_llm": False})
    client.post(f"/api/projects/{pid}/alignai/perspective", headers=ch, json={"responses": {"rev": "Includes unlimited revisions."}, "submit": True, "allow_llm": False})

    st1 = client.get(f"/api/projects/{pid}/alignai", headers=fh).json()
    run1_id = st1["latest_alignment_run"]["id"]
    fid1 = st1["latest_alignment_run"]["findings"][0]["id"]
    assert st1["latest_alignment_run"]["customer_submission_version"] == 1
    assert st1["latest_alignment_run"]["freelancer_submission_version"] == 1
    assert st1["latest_alignment_run"]["is_stale"] is False

    # Propose a resolution on run v1
    r_old = client.post(
        f"/api/projects/{pid}/alignai/findings/{fid1}/resolutions",
        headers=fh,
        json={"resolution_type": "revised_wording", "proposed_text": "3 revision rounds included."},
    )
    assert r_old.status_code == 201
    old_res_id = r_old.json()["id"]

    # Customer submits a NEWER perspective v2 -> run1 becomes stale & fresh run2 is computed!
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=ch,
        json={"responses": {"rev": "Includes 2 revision rounds max."}, "submit": True, "allow_llm": False},
    )

    st2 = client.get(f"/api/projects/{pid}/alignai", headers=fh).json()
    assert st2["latest_alignment_run"]["id"] != run1_id
    assert st2["latest_alignment_run"]["customer_submission_version"] == 2
    assert st2["latest_alignment_run"]["is_stale"] is False
    assert st2["historical_runs_count"] >= 1

    # Old run still preserved in DB with is_stale=True
    with SessionLocal() as db:
        old_run = db.query(AlignmentRun).filter(AlignmentRun.id == run1_id).first()
        assert old_run is not None and old_run.is_stale is True

    # Attempting to approve obsolete resolution from stale run1 -> 409 Conflict!
    app_old = client.post(f"/api/projects/{pid}/alignai/resolutions/{old_res_id}/approve", headers=ch, json={"approve": True})
    assert app_old.status_code == 409


def test_v5_09_structured_requirement_brief_readiness_task_sync():
    """Section 7: Mutual approval updates structured Requirement, Clarification, Brief JSON+MD, Readiness & Tasks without mutating Approved Brief v1."""
    pid, fh, ch = _setup_shared_project(
        "sync",
        "Build a yoga studio website with class schedule and booking. Need a modern look.",
    )
    # Generate execution plan so task synchronization is also verified!
    plan_resp = client.post(f"/api/projects/{pid}/generate-plan", headers=fh)
    assert plan_resp.status_code in {200, 201}, plan_resp.text

    # Approve Brief v1
    proj_det = client.get(f"/api/projects/{pid}", headers=fh).json()
    b1_id, b1_hash = proj_det["briefs"][0]["id"], proj_det["briefs"][0]["content_hash"]
    assert client.post(f"/api/briefs/{b1_id}/approve", headers=fh, json={"note": "Approved"}).status_code == 200
    assert client.post(f"/api/briefs/{b1_id}/approve", headers=ch, json={"note": "Approved"}).status_code == 200

    # AlignAI mismatch on new scope + mutual approval
    client.post(f"/api/projects/{pid}/alignai/perspective", headers=fh, json={"responses": {"scope": "Class schedule display only; no online payments."}, "submit": True, "allow_llm": False})
    client.post(f"/api/projects/{pid}/alignai/perspective", headers=ch, json={"responses": {"scope": "Online Stripe checkout for class passes."}, "submit": True, "allow_llm": False})

    st = client.get(f"/api/projects/{pid}/alignai", headers=fh).json()
    fid = st["latest_alignment_run"]["findings"][0]["id"]

    res_p = client.post(
        f"/api/projects/{pid}/alignai/findings/{fid}/resolutions",
        headers=ch,
        json={"resolution_type": "new_scope_request", "proposed_text": "Include Stripe checkout for class passes as confirmed Phase 1 deliverable."},
    )
    assert res_p.status_code == 201
    res_id = res_p.json()["id"]

    app_r = client.post(f"/api/projects/{pid}/alignai/resolutions/{res_id}/approve", headers=fh, json={"approve": True})
    assert app_r.status_code == 200
    body = app_r.json()
    assert body["mutually_approved"] is True
    sync = body["sync_summary"]
    assert sync["requirement_action"] in {"updated_confirmed_requirement", "created_confirmed_requirement"}
    assert sync["brief_action"] == "created_revised_draft_preserving_approved_brief"
    assert sync["change_request_id"] is not None
    assert sync["updated_readiness_score"] is not None
    assert len(sync["tasks_updated"]) >= 1

    # Verify Approved Brief v1 is STILL 100% immutable AND Revised Draft v2 has consistent structured JSON + Markdown!
    b_after = client.get(f"/api/projects/{pid}", headers=fh).json()["briefs"]
    assert len(b_after) >= 2
    orig_b1 = next(b for b in b_after if b["id"] == b1_id)
    assert orig_b1["status"] == "approved" and orig_b1["content_hash"] == b1_hash
    rev_b2 = b_after[0]
    assert rev_b2["status"] == "draft"
    assert "Include Stripe checkout for class passes" in rev_b2["markdown_text"]
    assert len(rev_b2["content_json"]["deliverables_checklist"]) >= 1
    assert len(rev_b2["content_json"]["alignai_resolutions"]) >= 1


# ---------------------------------------------------------------------------
# Section 8 & 9: Complete Critic Coverage & Zero AlignAI 2,000-Char Truncation
# ---------------------------------------------------------------------------
def test_v5_10_critic_complete_coverage_no_60_item_cap_and_source_chunking():
    """Section 8: Critic must verify >65 requirements on a >5,000-char request without silent truncation."""
    long_text = " ".join(f"Deliver capability module {i} for enterprise audit pipeline." for i in range(1, 90))
    assert len(long_text) > 5000
    tracker = DecisionStateTracker(original_text=long_text, sentences=[{"text": long_text, "start": 0, "end": len(long_text)}], requirements=[], clarifications=[])
    reqs = [
        RequirementOut(
            id=f"REQ-{i:03d}", req_code=f"REQ-{i:03d}", title=f"Capability module {i}",
            description=f"Module {i}", category="functional", requirement_type="functional",
            status="confirmed",
            source_quote=f"Deliver capability module {i}" if i < 67 else "",
            exact_match_verified=(i < 67),
            semantic_support="supported" if i < 67 else "unsupported",
        )
        for i in range(1, 69)  # 68 items -> exceeds old 4*15=60 cap!
    ]
    audited, _, _, summary, _ = _run(
        run_independent_critic_and_correction(
            original_text=long_text, requirements=reqs, missing_decisions=[], questions=[], conflicts=[],
            tracker=tracker, allow_llm_critic=False,
        )
    )
    assert summary["total_candidate_requirements"] == 68
    assert summary["requirements_verified"] == 68
    assert summary["remaining_unverified_items"] == 0
    assert summary["failed_verification_batches"] == 0
    assert summary["verification_complete"] is True
    # Items 67 & 68 (beyond old 60-item cap) MUST be caught & downgraded!
    assert audited[66].status == "unclear"
    assert audited[67].status == "unclear"


def test_v5_11_alignai_long_submission_zero_2000_char_truncation():
    """Section 9: Critical conflict placed AFTER char 2,600 in participant submission MUST still be detected."""
    filler = " ".join(f"Standard informational section {i} detailing studio background and team credentials." for i in range(1, 42))
    assert len(filler) > 2500
    c_sub = PerspectiveSubmission(
        id="sub-long-c", project_id="p-long", user_id="u-c", author_name="Client", role="customer", version_number=1,
        status="submitted",
        responses_json={"overview": filler, "payments": "Customers must pay online via Stripe credit card checkout."},
        freeform_summary="",
    )
    f_sub = PerspectiveSubmission(
        id="sub-long-f", project_id="p-long", user_id="u-f", author_name="Dev", role="freelancer", version_number=1,
        status="submitted",
        responses_json={"overview": filler, "payments": "No online payments; customers pay in person at reception."},
        freeform_summary="",
    )
    proj = Project(id="p-long", owner_id="u-f", title="Long Submission Test", category="website_development")
    res = _run(
        run_dual_perspective_alignment(
            project=proj, customer_sub=c_sub, freelancer_sub=f_sub, requirements=[], sources=[], allow_llm=False
        )
    )
    assert res["coverage"]["complete_coverage"] is True
    assert any(f["alignment_status"] == "conflicting" and "payment" in f["topic_title"].lower() for f in res["findings"]), (
        f"Payment conflict past char 2,500 was missed! Findings: {[f['topic_title'] for f in res['findings']]}"
    )


# ---------------------------------------------------------------------------
# Sections 14 & 15: Production Secret & OTP Bypass Security Guards
# ---------------------------------------------------------------------------
def test_v5_12_security_production_secret_and_otp_bypass_guard():
    """Production startup rejects default dev SECRET_KEY; REQUIRE_EMAIL_OTP blocks unverified invitation acceptance."""
    from app.config import Settings

    bad_prod = Settings(app_env="production", secret_key="dev-only-briefready-secret-key-change-in-production-32bytes")
    with patch("app.main.get_settings", return_value=bad_prod):
        failed = False
        try:
            validate_production_secrets()
        except RuntimeError:
            failed = True
        assert failed is True, "Production mode MUST reject default dev-only SECRET_KEY!"

    # Test REQUIRE_EMAIL_OTP=true blocks bypassing OTP on invitation accept
    f_tok = _reg_and_token("v5_otp_free@briefready-v5.com", "OTP Freelancer", "freelancer")
    fh = {"Authorization": f"Bearer {f_tok}"}
    p = client.post("/api/projects", headers=fh, json={"title": "OTP Guard Proj", "initial_request": "Build a blog website.", "allow_llm": False})
    pid = p.json()["project"]["id"]
    inv = client.post(f"/api/projects/{pid}/invitations", headers=fh, json={"recipient_email": "v5_otp_cust@briefready-v5.com"})
    tok = inv.json()["token"]

    with patch.dict(os.environ, {"REQUIRE_EMAIL_OTP": "true"}):
        acc = client.post(
            f"/api/invitations/{tok}/accept",
            json={"email": "v5_otp_cust@briefready-v5.com", "full_name": "OTP Cust", "password": "StrongPassword123!"},
        )
        assert acc.status_code == 403, f"Expected 403 when OTP required but omitted; got {acc.status_code}: {acc.text}"


# ---------------------------------------------------------------------------
# Real-Environment Bug Fix Regression: CORS Preflights & Local Registration
# ---------------------------------------------------------------------------
def test_v5_13_cors_preflight_and_registration_local_dev_origins():
    """Verify OPTIONS /api/categories & /api/auth/register return 200 (never 400) for local dev origins and lock down production."""
    import uuid
    from app.config import Settings

    # 1. Local dev preflight probes MUST all return 200 OK with exact origin echoed
    for origin in [
        "http://localhost:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:4173",
        "http://192.168.1.42:5173",
    ]:
        for path, method in [("/api/categories", "GET"), ("/api/auth/register", "POST")]:
            r = client.options(
                path,
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": method,
                    "Access-Control-Request-Headers": "content-type,authorization",
                },
            )
            assert r.status_code == 200, f"Preflight {method} {path} from {origin} failed with {r.status_code}: {r.text}"
            assert r.headers.get("access-control-allow-origin") == origin

    # 2. Production Settings MUST disable dev regex and reject wildcard '*'
    prod = Settings(
        app_env="production",
        secret_key="a" * 48,
        cors_origins="https://briefready.vercel.app/, *",
        frontend_url="https://briefready.vercel.app/",
    )
    assert prod.dev_cors_origin_regex is None
    assert prod.cors_origin_list == ["https://briefready.vercel.app"]
    assert "*" not in prod.cors_origin_list

    # 3. Full registration -> duplicate 409 -> wrong password 401 -> valid login 200
    reg_email = f"v5_cors_reg_{uuid.uuid4().hex[:6]}@briefready-v5.com"
    r_reg = client.post(
        "/api/auth/register",
        json={"email": reg_email, "password": "StrongPassword123!", "full_name": "Real Env Tester", "role": "freelancer"},
    )
    assert r_reg.status_code == 201, r_reg.text
    assert r_reg.json()["access_token"]

    r_dup = client.post(
        "/api/auth/register",
        json={"email": reg_email, "password": "StrongPassword123!", "full_name": "Real Env Tester", "role": "freelancer"},
    )
    assert r_dup.status_code == 409

    r_bad = client.post("/api/auth/login", json={"email": reg_email, "password": "WrongPassword999!"})
    assert r_bad.status_code == 401

    r_ok = client.post("/api/auth/login", json={"email": reg_email, "password": "StrongPassword123!"})
    assert r_ok.status_code == 200 and r_ok.json()["access_token"]


# ---------------------------------------------------------------------------
# Functional Bug Fix Regressions: Quick Answers, Brief Approvals & Video Domain AI
# ---------------------------------------------------------------------------
def test_v5_14_quick_answer_persistence_uncertain_pending_and_reanalysis_resilience():
    """Verify Not sure/Decide later stay pending, duplicate clicks are idempotent, and reanalysis failure never loses saved answer."""
    import uuid

    tag = uuid.uuid4().hex[:6]
    f_tok = _reg_and_token(f"v5_qa_free_{tag}@briefready-v5.com", "QA Freelancer", "freelancer")
    fh = {"Authorization": f"Bearer {f_tok}"}
    p = client.post(
        "/api/projects",
        headers=fh,
        json={
            "title": "Ceramic Studio Site",
            "customer_name": "Nina",
            "category": "auto",
            "initial_request": "Build a website for our ceramic studio with class schedule and workshop signup. No online payments.",
            "analyse_immediately": True,
        },
    )
    assert p.status_code == 201, p.text
    pid = p.json()["project"]["id"]
    det = client.get(f"/api/projects/{pid}", headers=fh).json()
    assert len(det["questions"]) >= 2
    q1 = det["questions"][0]
    q2 = det["questions"][1]

    # 1. 'not_sure' MUST keep status='pending' (NOT confirmed/answered!)
    r_ns = client.post(
        f"/api/questions/{q1['id']}/answer",
        headers=fh,
        json={"answer_type": "not_sure", "answer_text": "Not sure — please recommend", "rerun_analysis": True},
    )
    assert r_ns.status_code == 200, r_ns.text
    b_ns = r_ns.json()
    assert b_ns["answer_saved"] is True
    assert b_ns["status"] == "pending"
    assert b_ns["analysis_status"] == "skipped_uncertain"

    # 2. Idempotent duplicate click on same question returns idempotent_replay=True
    r_dup = client.post(
        f"/api/questions/{q1['id']}/answer",
        headers=fh,
        json={"answer_type": "not_sure", "answer_text": "Not sure — please recommend", "rerun_analysis": False},
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["idempotent_replay"] is True

    # 3. Simulated AI reanalysis failure MUST NOT lose the saved answer!
    with patch("app.routers.projects_router.run_and_persist_project_analysis", side_effect=RuntimeError("Simulated LLM timeout")):
        r_fail = client.post(
            f"/api/questions/{q2['id']}/answer",
            headers=fh,
            json={"answer_type": "custom", "answer_text": "Target launch is June 15, 2026", "rerun_analysis": True},
        )
    assert r_fail.status_code == 200, r_fail.text
    bf = r_fail.json()
    assert bf["answer_saved"] is True
    assert bf["status"] == "answered"
    assert bf["analysis_status"] == "failed"
    assert bf["analysis_error"]

    # Confirm answer actually survived in DB
    det_after = client.get(f"/api/projects/{pid}", headers=fh).json()
    q2_after = next(q for q in det_after["questions"] if q["id"] == q2["id"])
    assert q2_after["status"] == "answered"
    assert any("June 15, 2026" in a["answer_text"] for a in q2_after["answers"])


def test_v5_15_brief_approval_hash_binding_idempotency_and_stale_invalidation():
    """Verify Freelancer/Customer approval states, content-hash binding, idempotency, and stale-approval clearing on edit."""
    import uuid

    tag = uuid.uuid4().hex[:6]
    f_tok = _reg_and_token(f"v5_br_free_{tag}@briefready-v5.com", "Brief Freelancer", "freelancer")
    fh = {"Authorization": f"Bearer {f_tok}"}
    p = client.post(
        "/api/projects",
        headers=fh,
        json={
            "title": "Podcast Editing Package",
            "customer_name": "Rohan",
            "category": "auto",
            "initial_request": "Edit 4 podcast episodes with audio cleanup and 2 revision rounds included.",
            "analyse_immediately": True,
        },
    )
    assert p.status_code == 201
    pid = p.json()["project"]["id"]

    # Invite & join customer
    inv = client.post(f"/api/projects/{pid}/invitations", headers=fh, json={"recipient_email": f"v5_br_cust_{tag}@briefready-v5.com"}).json()
    acc = client.post(
        f"/api/invitations/{inv['token']}/accept",
        json={"email": f"v5_br_cust_{tag}@briefready-v5.com", "full_name": "Rohan Client", "password": "StrongPassword123!"},
    )
    assert acc.status_code == 200
    ch = {"Authorization": f"Bearer {acc.json()['auth']['access_token']}"}

    det = client.get(f"/api/projects/{pid}", headers=fh).json()
    bv = det["briefs"][0]
    assert bv["approval_stage"] == "draft"

    # Mismatched content hash MUST be rejected with 409
    bad_hash = client.post(f"/api/briefs/{bv['id']}/approve", headers=fh, json={"expected_content_hash": "deadbeef"})
    assert bad_hash.status_code == 409

    # Freelancer approves with matching content hash
    f_app = client.post(f"/api/briefs/{bv['id']}/approve", headers=fh, json={"expected_content_hash": bv["content_hash"]})
    assert f_app.status_code == 200, f_app.text
    assert f_app.json()["approval_stage"] == "awaiting_customer_approval"
    assert f_app.json()["message"] == "Freelancer approved. Awaiting customer approval."

    # Idempotent replay returns idempotent_replay=True
    f_app2 = client.post(f"/api/briefs/{bv['id']}/approve", headers=fh, json={"expected_content_hash": bv["content_hash"]})
    assert f_app2.status_code == 200 and f_app2.json()["idempotent_replay"] is True

    # Editing markdown AFTER freelancer single-party approval MUST invalidate stale approval!
    edited = client.patch(
        f"/api/briefs/{bv['id']}",
        headers=fh,
        json={"markdown_text": bv["markdown_text"] + "\n\nUpdated note: Add intro jingle mix."},
    )
    assert edited.status_code == 200
    ed_body = edited.json()
    assert ed_body["stale_approvals_invalidated"] == 1
    assert ed_body["approval_stage"] == "draft"
    assert len(ed_body["approvals"]) == 0

    # Fresh mutual approval by freelancer + customer on updated content hash
    new_hash = ed_body["content_hash"]
    r1 = client.post(f"/api/briefs/{bv['id']}/approve", headers=fh, json={"expected_content_hash": new_hash})
    assert r1.status_code == 200 and r1.json()["approval_stage"] == "awaiting_customer_approval"
    r2 = client.post(f"/api/briefs/{bv['id']}/approve", headers=ch, json={"expected_content_hash": new_hash})
    assert r2.status_code == 200
    assert r2.json()["approval_stage"] == "mutually_approved"
    assert r2.json()["message"] == "Mutually approved — ready for execution."


def test_v5_16_youtube_video_editing_domain_context_and_no_repeated_questions():
    """Verify YouTube video editing request detects video_editing, bans software jargon, and avoids repeated/duplicate questions."""
    req_text = (
        "Hi, I need a video editor for my lifestyle YouTube channel. "
        "We need 4 videos per month (8-12 minutes each) with colour grading, clean subtitles, and 2 revision rounds included. "
        "I haven't decided yet whether we also need Instagram Reels cuts."
    )
    # Even if legacy default explicit_category='website_development' is sent, strong video_editing domain MUST win!
    res = _run(orchestrator.run_analysis(request_text=req_text, explicit_category="website_development", allow_llm=False))
    assert res.project_category == "video_editing", f"Expected video_editing, got {res.project_category}"

    all_q_blob = " || ".join(f"{q.question} {q.simple_question} {' '.join(q.suggested_options)}" for q in res.clarification_questions).lower()
    for banned in [
        "interactive behaviour",
        "interactive behavior",
        "hosting and deployment",
        "performance/device checklist",
        "device support",
        "this lifestyle ready",
        "lean mvp budget",
    ]:
        assert banned not in all_q_blob, f"Inappropriate jargon '{banned}' leaked into video editing questions: {all_q_blob}"

    # Must NOT ask how many revision rounds since "2 revision rounds" is already explicitly confirmed!
    for q in res.clarification_questions:
        ql = q.question.lower()
        assert not ("revision" in ql and ("how many" in ql or "rounds should be included" in ql)), (
            f"Repeated already-confirmed revision rounds question: {q.question}"
        )
        assert not (("subtitles" in ql or "colour grading" in ql or "color grading" in ql) and ("optional" in ql or "phase 2" in ql or "saved for later" in ql)), (
            f"Treated explicitly requested video deliverable as optional: {q.question}"
        )

    # At most ONE question mentioning Instagram Reels (zero duplicates!)
    reels_qs = [q for q in res.clarification_questions if "reel" in q.question.lower() or "instagram" in q.question.lower()]
    assert len(reels_qs) <= 1, f"Duplicate Instagram Reels questions generated: {[q.question for q in reels_qs]}"
