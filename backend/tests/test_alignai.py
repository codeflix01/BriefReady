"""BriefReady V4 — Comprehensive AlignAI (Expectation Twin + AI Scope Mediator) Test Suite.

Covers ALL 16 mandatory AlignAI scenarios (Section 19):
  1. Completely aligned expectations (including semantic equivalence with different wording)
  2. Customer expects online payment vs. Freelancer expects offline payment
  3. Customer mentions a feature Freelancer has not addressed (missing_counterpart_confirmation, NOT conflict)
  4. Explicit disagreement on revision limits
  5. Different interpretations of Definition of Done
  6. Conflicting deadlines
  7. Conditional requirements difference
  8. Different deliverable boundaries (online purchasing + personalized workout plans vs display + enquiry)
  9. Resolved disagreements updating both dashboards & alignment score
 10. Independent submission privacy (locked before both submit)
 11. Mutual resolution approval (requires both customer & freelancer)
 12. Immutable approved brief preservation (creates Revised Draft v2 without mutating Approved v1)
 13. Cross-project access isolation (403 for outsider)
 14. AI provider fallback transparency
 15. Unfamiliar project domain (industrial motor vibration monitoring)
 16. Hindi-English mixed-language perspectives
"""

from __future__ import annotations

import uuid
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app

init_db()
client = TestClient(app)


def _register_and_headers(prefix: str, role: str) -> tuple[dict[str, str], str]:
    email = f"{prefix}_{uuid.uuid4().hex[:8]}@briefready-test.com"
    resp = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": f"{prefix.title()} User", "password": "StrongPassword123!", "role": role},
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}, email


def _setup_shared_project(title: str, initial_request: str, category: str = "website_development"):
    free_h, _ = _register_and_headers("free", "freelancer")
    cust_h, cust_email = _register_and_headers("cust", "customer")

    proj = client.post(
        "/api/projects",
        headers=free_h,
        json={
            "title": title,
            "customer_name": "Client User",
            "customer_email": cust_email,
            "category": category,
            "initial_request": initial_request,
            "analyse_immediately": True,
        },
    )
    assert proj.status_code == 201, proj.text
    pid = proj.json()["project"]["id"]

    inv = client.post(
        f"/api/projects/{pid}/invitations",
        headers=free_h,
        json={"recipient_email": cust_email, "recipient_name": "Client User"},
    )
    assert inv.status_code == 201, inv.text
    token = inv.json()["token"]

    acc = client.post(
        f"/api/invitations/{token}/accept",
        json={"email": cust_email, "full_name": "Client User"},
    )
    assert acc.status_code == 200, acc.text
    cust_token = acc.json()["auth"]["access_token"]
    return pid, free_h, {"Authorization": f"Bearer {cust_token}"}


# ---------------------------------------------------------------------------
# SCENARIOS 1 & 10 & 14: Aligned Semantic Equivalence + Independent Privacy + Fallback Transparency
# ---------------------------------------------------------------------------
def test_alignai_01_10_14_aligned_equivalence_privacy_and_fallback():
    pid, free_h, cust_h = _setup_shared_project(
        "Oakwood Dental Booking",
        "Build a website for our dental clinic so patients can reserve appointments online and view clinic hours.",
    )

    # Dynamic prompts tailored to THIS project
    st_c0 = client.get(f"/api/projects/{pid}/alignai", headers=cust_h).json()
    assert "Oakwood Dental Booking" in st_c0["dynamic_prompts"][0]["label"]
    assert st_c0["both_submitted"] is False

    # Scenario 10: Freelancer submits FIRST; Customer MUST NOT see Freelancer's text before submitting!
    r_f = client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=free_h,
        json={
            "responses": {"understood_functionality": "Users will be able to schedule appointments using the website and view clinic opening hours."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    assert r_f.status_code == 201
    assert r_f.json()["both_submitted"] is False

    # Customer inspects BEFORE submitting -> counterpart MUST be privacy_locked!
    st_c_locked = client.get(f"/api/projects/{pid}/alignai", headers=cust_h).json()
    assert st_c_locked["counterpart_submission"]["privacy_locked"] is True
    assert "responses" not in st_c_locked["counterpart_submission"]
    assert st_c_locked["latest_alignment_run"] is None

    # Customer now submits semantically equivalent wording!
    r_c = client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=cust_h,
        json={
            "responses": {"core_outcomes": "Customers should reserve appointments online and view clinic hours."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    assert r_c.status_code == 201
    assert r_c.json()["both_submitted"] is True

    st_final = client.get(f"/api/projects/{pid}/alignai", headers=cust_h).json()
    run = st_final["latest_alignment_run"]
    assert run is not None
    # Scenario 14: Honest fallback transparency
    assert run["processing_mode"] == "deterministic_fallback"
    assert run["stage_modes"]["comparison"] == "deterministic_neural_fallback"
    # Scenario 1: Semantic equivalence recognized as aligned, high score, 0 conflicts
    assert any(f["alignment_status"] == "aligned" for f in run["findings"])
    assert not any(f["alignment_status"] == "conflicting" for f in run["findings"])
    assert run["alignment_score"] >= 80.0


# ---------------------------------------------------------------------------
# SCENARIOS 2 & 8: Online vs Offline Payment + Deliverable Boundaries (Workout Plans vs Enquiry)
# ---------------------------------------------------------------------------
def test_alignai_02_08_payment_conflict_and_deliverable_boundaries():
    pid, free_h, cust_h = _setup_shared_project(
        "Apex Athletics Membership Site",
        "Build a website for our fitness studio with membership options and personal training.",
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=cust_h,
        json={
            "responses": {
                "essential_features": "Customers should purchase memberships online and receive personalised workout plans."
            },
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=free_h,
        json={
            "responses": {
                "understood_functionality": "The website will display membership options and allow personal training enquiries. Offline payment at reception only."
            },
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    run = client.get(f"/api/projects/{pid}/alignai", headers=free_h).json()["latest_alignment_run"]
    titles = " | ".join(f["topic_title"].lower() for f in run["findings"])
    assert "payment" in titles, f"Expected payment conflict finding in {titles}"
    assert "workout" in titles or "personalised" in titles, f"Expected personalized workout plan boundary finding in {titles}"
    assert any(f["alignment_status"] == "conflicting" for f in run["findings"])
    assert len(run["critical_mismatches"]) >= 1


# ---------------------------------------------------------------------------
# SCENARIO 3: Unaddressed Feature -> missing_counterpart_confirmation (NOT Rejection/Conflict)
# ---------------------------------------------------------------------------
def test_alignai_03_missing_counterpart_confirmation_not_conflict():
    pid, free_h, cust_h = _setup_shared_project(
        "GreenLeaf Nursery Site",
        "Build a website showing plant care guides and store location.",
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=cust_h,
        json={
            "responses": {
                "core_outcomes": "Display plant care guides and store location.",
                "essential_features": "Also include a seasonal watering reminder calendar PDF download.",
            },
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=free_h,
        json={
            "responses": {"understood_functionality": "Display plant care guides and store location map."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    run = client.get(f"/api/projects/{pid}/alignai", headers=cust_h).json()["latest_alignment_run"]
    pdf_findings = [f for f in run["findings"] if "calendar" in (f["customer_statement"] or "").lower() or "pdf" in (f["customer_statement"] or "").lower()]
    assert pdf_findings, "Expected unaddressed PDF calendar feature to appear in alignment matrix"
    assert pdf_findings[0]["alignment_status"] == "missing_counterpart_confirmation"
    assert pdf_findings[0]["alignment_status"] != "conflicting"


# ---------------------------------------------------------------------------
# SCENARIOS 4, 5, 6, 7: Revisions + Definition of Done + Deadlines + Conditional Scope
# ---------------------------------------------------------------------------
def test_alignai_04_05_06_07_revisions_done_deadlines_conditional():
    pid, free_h, cust_h = _setup_shared_project(
        "Lumina Architecture Portfolio",
        "Build a portfolio website for our architecture firm with project showcase and contact form.",
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=cust_h,
        json={
            "responses": {
                "deliverables_and_exclusions": "Include unlimited revisions and maybe add a client login portal in Phase 2.",
                "timeline_and_responsibilities": "Target delivery deadline is May 10, 2026.",
                "definition_of_done": "Complete when deployed live on our domain with production launch and SEO setup.",
            },
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=free_h,
        json={
            "responses": {
                "deliverables_and_boundaries": "Includes 2 revision rounds on design layouts.",
                "dependencies_and_timeline": "Target delivery date is May 25, 2026.",
                "completion_criteria": "Complete at staging link review and code handover without deployment.",
            },
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    run = client.get(f"/api/projects/{pid}/alignai", headers=free_h).json()["latest_alignment_run"]
    cats = {f["disagreement_category"] for f in run["findings"]}
    titles = " | ".join(f["topic_title"].lower() for f in run["findings"])
    assert "revision" in titles
    assert "deadline" in titles or "timeline_disagreement" in cats
    assert "definition of done" in titles
    assert "conditional" in titles or "conditional_difference" in cats


# ---------------------------------------------------------------------------
# SCENARIOS 9, 11, 12: Mediation + Mutual Resolution Approval + Immutable Approved Brief Preservation
# ---------------------------------------------------------------------------
def test_alignai_09_11_12_mediation_mutual_resolution_and_immutable_brief():
    pid, free_h, cust_h = _setup_shared_project(
        "Harbor Bistro Site",
        "Build a website for Harbor Bistro with menu and table booking.",
    )

    # First approve Brief v1 by BOTH freelancer & customer -> becomes IMMUTABLE approved baseline!
    proj_det = client.get(f"/api/projects/{pid}", headers=free_h).json()
    v1_id = proj_det["briefs"][0]["id"]
    v1_hash_before = proj_det["briefs"][0]["content_hash"]
    assert client.post(f"/api/briefs/{v1_id}/approve", headers=free_h, json={"note": "LGTM"}).status_code == 200
    assert client.post(f"/api/briefs/{v1_id}/approve", headers=cust_h, json={"note": "Approved"}).status_code == 200

    # Submit conflicting booking confirmation perspectives (instant vs manual approval)
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=cust_h,
        json={
            "responses": {"essential_features": "Table appointments must be instantly confirmed automatically."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    client.post(
        f"/api/projects/{pid}/alignai/perspective",
        headers=free_h,
        json={
            "responses": {"understood_functionality": "Table requests will remain pending until staff approve them manually."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )

    run = client.get(f"/api/projects/{pid}/alignai", headers=free_h).json()["latest_alignment_run"]
    conflict_f = next(f for f in run["findings"] if f["alignment_status"] == "conflicting")
    old_score = run["alignment_score"]

    # Run neutral AI Scope Mediator
    med = client.post(f"/api/projects/{pid}/alignai/findings/{conflict_f['id']}/mediate?allow_llm=false", headers=free_h)
    assert med.status_code == 200
    assert len(med.json()["neutral_options"]) >= 2
    assert "not a legal arbitrator" in med.json()["disclaimer"].lower()

    # Customer proposes resolution -> stays pending_counterpart_approval (Scenario 11)
    prop = client.post(
        f"/api/projects/{pid}/alignai/findings/{conflict_f['id']}/resolutions",
        headers=cust_h,
        json={
            "resolution_type": "revised_wording",
            "proposed_text": "Tables up to 4 guests confirm instantly; larger parties require manual staff approval.",
        },
    )
    assert prop.status_code == 201
    res_id = prop.json()["id"]
    assert prop.json()["approval_status"] == "pending_counterpart_approval"

    # Freelancer mutually approves resolution -> updates alignment score & creates Revised Draft v2!
    appr = client.post(
        f"/api/projects/{pid}/alignai/resolutions/{res_id}/approve",
        headers=free_h,
        json={"approve": True},
    )
    assert appr.status_code == 200
    assert appr.json()["mutually_approved"] is True
    assert appr.json()["finding_status"] == "resolved"
    assert appr.json()["new_alignment_score"] > old_score

    # Scenario 9: Both Customer & Freelancer dashboards reflect resolved status & higher score
    st_c = client.get(f"/api/projects/{pid}/alignai", headers=cust_h).json()["latest_alignment_run"]
    st_f = client.get(f"/api/projects/{pid}/alignai", headers=free_h).json()["latest_alignment_run"]
    assert st_c["alignment_score"] == st_f["alignment_score"] > old_score

    # Scenario 12: Approved Brief v1 MUST remain immutable and untouched; Revised Draft v2 created!
    briefs_after = client.get(f"/api/projects/{pid}", headers=free_h).json()["briefs"]
    assert len(briefs_after) >= 2
    v1_after = next(b for b in briefs_after if b["id"] == v1_id)
    assert v1_after["status"] == "approved"
    assert v1_after["content_hash"] == v1_hash_before
    assert any(b["status"] == "draft" and "AlignAI Resolution" in b["label"] for b in briefs_after)


# ---------------------------------------------------------------------------
# SCENARIO 13: Cross-Project Access Isolation (Outsider Blocked with 403)
# ---------------------------------------------------------------------------
def test_alignai_13_cross_project_access_isolation():
    pid, _, _ = _setup_shared_project("Private Legal Portal", "Build an internal PDF search portal.")
    outsider_h, _ = _register_and_headers("outsider", "freelancer")
    resp = client.get(f"/api/projects/{pid}/alignai", headers=outsider_h)
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# SCENARIOS 15 & 16: Unfamiliar Industrial Domain + Hinglish Mixed-Language Perspectives
# ---------------------------------------------------------------------------
def test_alignai_15_16_unfamiliar_domain_and_hinglish_perspectives():
    # Scenario 15: Unfamiliar industrial vibration monitoring
    pid_ind, free_h, cust_h = _setup_shared_project(
        "Motor Telemetry Plant 4",
        "Build a vibration monitoring dashboard for 12 factory motors with threshold alerts.",
        category="ai_ml_projects",
    )
    client.post(
        f"/api/projects/{pid_ind}/alignai/perspective",
        headers=cust_h,
        json={
            "responses": {"core_outcomes": "Stream live MQTT vibration readings every second with instant SMS alerts when motor vibration exceeds 7mm/s."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    client.post(
        f"/api/projects/{pid_ind}/alignai/perspective",
        headers=free_h,
        json={
            "responses": {"understood_functionality": "Dashboard displays daily uploaded CSV vibration logs without live MQTT streaming."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    run_ind = client.get(f"/api/projects/{pid_ind}/alignai", headers=free_h).json()["latest_alignment_run"]
    assert any(f["alignment_status"] in {"conflicting", "partially_aligned", "missing_counterpart_confirmation"} for f in run_ind["findings"])

    # Scenario 16: Hindi-English mixed perspectives
    pid_hi, free_hi, cust_hi = _setup_shared_project(
        "Shree Bakery Website",
        "Bakery ke liye cake catalog website banwana hai.",
    )
    client.post(
        f"/api/projects/{pid_hi}/alignai/perspective",
        headers=cust_hi,
        json={
            "responses": {"essential_features": "Customers ko website par UPI aur online pay karne ka option chahiye."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    client.post(
        f"/api/projects/{pid_hi}/alignai/perspective",
        headers=free_hi,
        json={
            "responses": {"out_of_scope": "Offline cash payment at reception only, online payment nahi rahega."},
            "freeform_summary": "",
            "submit": True,
            "allow_llm": False,
        },
    )
    run_hi = client.get(f"/api/projects/{pid_hi}/alignai", headers=free_hi).json()["latest_alignment_run"]
    assert any(f["alignment_status"] == "conflicting" and "payment" in f["topic_title"].lower() for f in run_hi["findings"])
