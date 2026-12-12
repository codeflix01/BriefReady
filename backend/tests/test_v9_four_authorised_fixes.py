"""Regression tests for the 4 authorised V9 fixes (preserving original V9 baseline)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from app.ai.agents.brief_agent import generate_project_brief
from app.main import app
from app.schemas.contracts import RequirementOut


def test_customer_cannot_create_project_and_passcode_invitation_flow():
    client = TestClient(app)
    sfx = uuid.uuid4().hex[:8]
    fl_email = f"v9_fl_{sfx}@example.com"
    cu_email = f"v9_cu_{sfx}@example.com"
    pw = "StrongPass123!"

    r_fl = client.post(
        "/api/auth/register",
        json={"email": fl_email, "full_name": "V9 Freelancer", "password": pw, "role": "freelancer"},
    )
    assert r_fl.status_code == 201
    fl_headers = {"Authorization": f"Bearer {r_fl.json()['access_token']}"}

    r_proj = client.post(
        "/api/projects",
        headers=fl_headers,
        json={
            "title": "V9 Passcode Test Portal",
            "category": "website_development",
            "customer_name": "Client",
            "customer_email": cu_email,
            "initial_request": "Build a modern clinic booking website. Budget is $3,000, launch by June 15, 2027.",
        },
    )
    assert r_proj.status_code == 201
    pid = r_proj.json()["project"]["id"]

    # Create passcode-protected invitation
    r_inv = client.post(
        f"/api/projects/{pid}/invitations",
        headers=fl_headers,
        json={"recipient_email": cu_email, "recipient_name": "V9 Client", "passcode": "PASS4321"},
    )
    assert r_inv.status_code == 201
    inv_body = r_inv.json()
    assert inv_body["passcode_protected"] is True
    token = inv_body["token"]

    r_insp = client.get(f"/api/invitations/{token}")
    assert r_insp.status_code == 200
    assert r_insp.json()["passcode_required"] is True

    # Missing passcode rejected with 401
    r_missing = client.post(
        f"/api/invitations/{token}/accept",
        json={"email": cu_email, "full_name": "V9 Client", "password": pw},
    )
    assert r_missing.status_code == 401

    # Wrong passcode rejected with 401
    r_wrong = client.post(
        f"/api/invitations/{token}/accept",
        json={"email": cu_email, "full_name": "V9 Client", "password": pw, "passcode": "BADCODE1"},
    )
    assert r_wrong.status_code == 401

    # Valid passcode succeeds
    r_ok = client.post(
        f"/api/invitations/{token}/accept",
        json={"email": cu_email, "full_name": "V9 Client", "password": pw, "passcode": "PASS4321"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["passcode_verified"] is True
    cu_headers = {"Authorization": f"Bearer {r_ok.json()['auth']['access_token']}"}

    # Customer cannot create projects (403)
    r_forbidden = client.post(
        "/api/projects",
        headers=cu_headers,
        json={
            "title": "Unauthorized Customer Project",
            "category": "website_development",
            "customer_name": "Self",
            "initial_request": "Build a website for me ASAP with dark theme.",
        },
    )
    assert r_forbidden.status_code == 403


def test_generated_draft_brief_formatting_cleaned():
    reqs = [
        RequirementOut(
            id="r1",
            title="Stated budget: $4,200,",
            description="Budget figure $4,200",
            category="budget",
            requirement_type="budget",
            status="confirmed",
            source_quote="Budget is $4,200,",
            exact_match_verified=True,
        ),
        RequirementOut(
            id="r2",
            title="Target timeline: March 20, 2027",
            description="Launch date",
            category="timeline",
            requirement_type="timeline",
            status="confirmed",
            source_quote="launch deadline March 20, 2027",
            exact_match_verified=True,
        ),
    ]
    brief = generate_project_brief("Clinic Booking", "website_development", reqs, [], [], [])
    assert not brief.budget.endswith(",")
    assert "Stated budget:" not in brief.budget
    assert "Target timeline:" not in brief.deadline
    assert "## 1. Project Objective" in brief.markdown
    assert "## 6. Key Project Parameters" in brief.markdown
    assert "> **Scope Status:**" in brief.markdown


def test_judge_demo_dual_role_isolated_workspaces():
    client = TestClient(app)

    # 1. Freelancer Demo
    r_fl = client.post("/api/demo/judge-workspace", json={"role": "freelancer", "login": True})
    assert r_fl.status_code == 200
    d_fl = r_fl.json()
    assert d_fl["active_role"] == "freelancer"
    p1 = d_fl["project_id"]
    p2 = d_fl["secondary_project_id"]
    assert p1 != p2
    fl_tok = d_fl["auth"]["access_token"]
    fl_h = {"Authorization": f"Bearer {fl_tok}"}

    assert client.get(f"/api/projects/{p1}", headers=fl_h).status_code == 200
    assert len(client.get(f"/api/projects/{p1}/briefdna", headers=fl_h).json()["nodes"]) >= 8
    assert len(client.get(f"/api/projects/{p1}/simulations", headers=fl_h).json()) >= 1
    assert len(client.get(f"/api/projects/{p1}/doneproof", headers=fl_h).json()["criteria"]) >= 1

    # Paired Customer can log into the EXACT same workspace using returned credentials
    r_cu_login = client.post("/api/auth/login", json=d_fl["customer_credentials"])
    assert r_cu_login.status_code == 200
    cu_h = {"Authorization": f"Bearer {r_cu_login.json()['access_token']}"}
    assert client.get(f"/api/projects/{p1}", headers=cu_h).status_code == 200
    assert client.post(
        "/api/projects",
        headers=cu_h,
        json={"title": "Blocked", "category": "website_development", "customer_name": "X", "initial_request": "Build site"},
    ).status_code == 403

    # 2. Separate Customer Demo session is completely isolated from Freelancer Demo session above
    r_cu_demo = client.post("/api/demo/judge-workspace", json={"role": "customer", "login": True})
    assert r_cu_demo.status_code == 200
    d_cu = r_cu_demo.json()
    assert d_cu["project_id"] != p1
    cu2_h = {"Authorization": f"Bearer {d_cu['auth']['access_token']}"}
    assert client.get(f"/api/projects/{p1}", headers=cu2_h).status_code == 403
    assert client.get(f"/api/projects/{d_cu['project_id']}/simulations", headers=cu2_h).status_code == 200
    assert client.get(f"/api/projects/{d_cu['secondary_project_id']}/alignai", headers=cu2_h).status_code == 200
