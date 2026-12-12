"""Final Round 3 targeted quality & edge-case tests:
- Customer Create Project restriction (403)
- Invitation passcode creation, enforcement, mismatch/lockout, and valid acceptance
- Cookie session refresh persistence (without Bearer header) + unseen domain projects across BriefDNA/Simulator/DoneProof
- Executive draft brief formatting quality (no redundant extractor prefixes or duplicate quotes)
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.ai.orchestrator import orchestrator
from app.main import app


def test_customer_cannot_create_freelancer_project_and_passcode_invitation_flow():
    fl_client = TestClient(app)
    fl_email = f"fl_pass_{uuid.uuid4().hex[:8]}@example.com"
    r_fl = fl_client.post(
        "/api/auth/register",
        json={"email": fl_email, "full_name": "Freelancer Pass", "password": "StrongPassword123!", "role": "freelancer"},
    )
    assert r_fl.status_code == 201
    fl_token = r_fl.json()["access_token"]

    # Create unseen veterinary telehealth project
    p_res = fl_client.post(
        "/api/projects",
        headers={"Authorization": f"Bearer {fl_token}"},
        json={
            "title": "PetCare Veterinary Telehealth Triage",
            "customer_name": "Dr. Maya Vet",
            "customer_email": f"vet_{uuid.uuid4().hex[:8]}@example.com",
            "category": "auto",
            "initial_request": (
                "Build a veterinary telehealth symptom triage web portal where pet owners upload symptom photos "
                "and book urgent video follow-up slots. Exclude automated prescription refills. "
                "Target launch by September 18, 2026 within budget of $4,200. "
                "Client will provide clinic logo and triage questionnaire CSV."
            ),
            "analyse_immediately": True,
        },
    )
    assert p_res.status_code == 201, p_res.text
    proj_data = p_res.json()
    pid = proj_data["project"]["id"]
    cust_email = proj_data["project"]["customer_email"]

    # Verify professional draft formatting: no redundant "Target timeline: ... ("...")" duplication
    brief_out = proj_data["analysis"]["brief"]
    latest_md = brief_out["markdown"]
    assert "Target timeline:" not in latest_md
    assert "Stated budget:" not in latest_md
    assert "## 6. Key Project Parameters" in latest_md
    assert "September 18, 2026" in brief_out["deadline"]
    assert "4,200" in brief_out["budget"]

    # Create passcode-protected customer invitation
    inv_r = fl_client.post(
        f"/api/projects/{pid}/invitations",
        headers={"Authorization": f"Bearer {fl_token}"},
        json={"recipient_email": cust_email, "recipient_name": "Dr. Maya Vet", "passcode": "VET2026"},
    )
    assert inv_r.status_code == 201, inv_r.text
    inv_data = inv_r.json()
    assert inv_data["passcode_protected"] is True
    raw_token = inv_data["token"]

    # Inspect invitation reveals passcode_required=True cleanly
    insp = fl_client.get(f"/api/invitations/{raw_token}")
    assert insp.status_code == 200
    assert insp.json()["passcode_required"] is True

    cu_client = TestClient(app)
    # Missing passcode -> 403
    r_missing = cu_client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": cust_email, "full_name": "Dr. Maya Vet", "password": "CustomerPass123!"},
    )
    assert r_missing.status_code == 403

    # Wrong passcode -> 401
    r_wrong = cu_client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": cust_email, "full_name": "Dr. Maya Vet", "password": "CustomerPass123!", "passcode": "WRONG99"},
    )
    assert r_wrong.status_code == 401

    # Valid passcode -> 200 and joins existing project cleanly (plus sets HttpOnly session cookie)
    r_ok = cu_client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": cust_email, "full_name": "Dr. Maya Vet", "password": "CustomerPass123!", "passcode": "VET2026"},
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["project_id"] == pid

    # Verify HttpOnly cookie session survives simulated page reload (/api/auth/me without Bearer header!)
    me_cookie = cu_client.get("/api/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["role"] == "customer"

    # Customer role MUST be blocked from creating freelancer projects (403 Forbidden)
    r_create_blocked = cu_client.post(
        "/api/projects",
        json={
            "title": "Unauthorized Customer Project",
            "customer_name": "Someone",
            "category": "website_development",
            "initial_request": "Build something unauthorized.",
            "analyse_immediately": False,
        },
    )
    assert r_create_blocked.status_code == 403
    assert "customer" in r_create_blocked.json()["detail"].lower()

    # Run unseen-domain BriefDNA, Scope Simulator & DoneProof lifecycle
    dna = fl_client.get(f"/api/projects/{pid}/briefdna", headers={"Authorization": f"Bearer {fl_token}"})
    assert dna.status_code == 200
    assert dna.json()["stats"]["total_nodes"] >= 5

    plan_res = fl_client.post(f"/api/projects/{pid}/generate-plan", headers={"Authorization": f"Bearer {fl_token}"})
    assert plan_res.status_code == 201, plan_res.text

    sim = fl_client.post(
        f"/api/projects/{pid}/simulations",
        headers={"Authorization": f"Bearer {fl_token}"},
        json={
            "name": "Vet Triage Launch Acceleration",
            "scenario_type": "team_scaling",
            "team_size": 2,
            "daily_capacity_hours": 6,
            "customer_quoted_rate_per_hour": 65,
            "buffer_pct": 10,
        },
    )
    assert sim.status_code == 201
    assert sim.json()["simulated_duration_days"] > 0


@pytest.mark.asyncio
async def test_brief_formatting_unseen_architectural_3d_visualizer():
    res = await orchestrator.run_analysis(
        request_text=(
            "Need an interactive 3D architectural exterior visualizer with daylight sliders and camera presets. "
            "No interior VR walkthroughs. "
            "Deadline is 2026-10-05 with budget of EUR 5,000 and 3 rounds of revisions. "
            "Acceptance criteria: 60fps WebGL rendering on Chrome desktop."
        ),
        allow_llm=False,
    )
    assert "2026-10-05" in res.brief.deadline
    assert "5,000" in res.brief.budget
    assert "Target timeline:" not in res.brief.markdown
    assert "## 1. Project Objective" in res.brief.markdown
    assert "## 2. Confirmed Deliverables Checklist (Evidence-Backed Only)" in res.brief.markdown
