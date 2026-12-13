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

    # 1. One-click Freelancer Demo (must NOT expose raw plaintext passwords in response!)
    r_fl = client.post("/api/demo/judge-workspace", json={"role": "freelancer", "login": True})
    assert r_fl.status_code == 200
    d_fl = r_fl.json()
    assert d_fl["active_role"] == "freelancer"
    assert "freelancer_credentials" not in d_fl and "customer_credentials" not in d_fl
    assert d_fl["role_switching_enabled"] is True
    p1 = d_fl["project_id"]
    p2 = d_fl["secondary_project_id"]
    assert p1 != p2
    fl_tok = d_fl["auth"]["access_token"]
    fl_h = {"Authorization": f"Bearer {fl_tok}"}

    assert client.get(f"/api/projects/{p1}", headers=fl_h).status_code == 200
    assert len(client.get(f"/api/projects/{p1}/briefdna", headers=fl_h).json()["nodes"]) >= 8
    assert len(client.get(f"/api/projects/{p1}/simulations", headers=fl_h).json()) >= 1
    assert len(client.get(f"/api/projects/{p1}/doneproof", headers=fl_h).json()["criteria"]) >= 1

    # Connected Role Switching within the SAME isolated workspace (no passwords/passcodes entered!)
    r_sw_cu = client.post("/api/demo/switch-role", headers=fl_h, json={"role": "customer", "project_id": p1})
    assert r_sw_cu.status_code == 200
    d_sw = r_sw_cu.json()
    assert d_sw["active_role"] == "customer"
    assert d_sw["project_id"] == p1
    assert d_sw["workspace_url"] == f"/portal/{p1}"
    cu_h = {"Authorization": f"Bearer {d_sw['auth']['access_token']}"}
    assert client.get(f"/api/projects/{p1}", headers=cu_h).status_code == 200
    assert client.post(
        "/api/projects",
        headers=cu_h,
        json={"title": "Blocked", "category": "website_development", "customer_name": "X", "initial_request": "Build site"},
    ).status_code == 403

    # Paired demo invite accepted seamlessly by authenticated connected demo session
    r_inv_demo = client.post(
        f"/api/projects/{p1}/invitations",
        headers=fl_h,
        json={"recipient_email": d_sw["auth"]["user"]["email"], "recipient_name": "Maya Patel"},
    )
    assert r_inv_demo.status_code == 201
    r_acc_demo = client.post(
        f"/api/invitations/{r_inv_demo.json()['token']}/accept",
        headers=fl_h,
        json={"email": d_sw["auth"]["user"]["email"], "full_name": "Maya Patel"},
    )
    assert r_acc_demo.status_code == 200

    # 2. Separate unauthenticated Customer Demo session is completely isolated from session #1 above
    iso_client = TestClient(app)
    r_cu_demo = iso_client.post("/api/demo/judge-workspace", json={"role": "customer", "login": True})
    assert r_cu_demo.status_code == 200
    d_cu = r_cu_demo.json()
    assert d_cu["project_id"] != p1
    cu2_h = {"Authorization": f"Bearer {d_cu['auth']['access_token']}"}
    assert iso_client.get(f"/api/projects/{p1}", headers=cu2_h).status_code == 403
    assert iso_client.post("/api/demo/switch-role", headers=cu2_h, json={"role": "freelancer", "project_id": p1}).status_code == 403
    assert iso_client.get(f"/api/projects/{d_cu['project_id']}/simulations", headers=cu2_h).status_code == 200
    assert iso_client.get(f"/api/projects/{d_cu['secondary_project_id']}/alignai", headers=cu2_h).status_code == 200


def test_scope_simulator_missing_estimates_never_claim_confirmed_zero():
    from decimal import Decimal
    from app.ai.agents.scope_simulator_engine import SimTaskNode, compare_baseline_and_proposed, compute_cpm_schedule

    base = compute_cpm_schedule([SimTaskNode(task_key="T1", title="Base Task", effort_hours=Decimal("6.00"))])
    prop = compute_cpm_schedule([
        SimTaskNode(task_key="T1", title="Base Task", effort_hours=Decimal("6.00")),
        SimTaskNode(task_key="T2", title="New Unestimated Feature", effort_hours=None, change_tag="added"),
    ])
    cmp = compare_baseline_and_proposed(base, prop)
    assert cmp["impact_pending"] is True
    assert cmp["estimate_status"] == "pending_estimates"
    assert cmp["unestimated_changed_count"] == 1


def test_multi_user_customer_freelancer_dashboard_rbac_and_cost_isolation():
    import uuid
    client = TestClient(app)
    tag = uuid.uuid4().hex[:6]

    f1_tok = client.post("/api/auth/register", json={"email": f"f1_{tag}@example.com", "full_name": "Freelancer One", "password": "Password123!", "role": "freelancer"}).json()["access_token"]
    f2_tok = client.post("/api/auth/register", json={"email": f"f2_{tag}@example.com", "full_name": "Freelancer Two", "password": "Password123!", "role": "freelancer"}).json()["access_token"]
    c1_tok = client.post("/api/auth/register", json={"email": f"c1_{tag}@example.com", "full_name": "Customer One", "password": "Password123!", "role": "customer"}).json()["access_token"]
    f1_h, f2_h, c1_h = {"Authorization": f"Bearer {f1_tok}"}, {"Authorization": f"Bearer {f2_tok}"}, {"Authorization": f"Bearer {c1_tok}"}

    # F1 creates shared project + private project; F2 creates private project
    p_shared = client.post("/api/projects", headers=f1_h, json={"title": "Shared Cafe", "customer_name": "Customer One", "category": "website_development", "initial_request": "Build cafe site for $1200", "analyse_immediately": False}).json()["project"]["id"]
    p_priv = client.post("/api/projects", headers=f1_h, json={"title": "F1 Private Stealth", "customer_name": "Stealth", "category": "website_development", "initial_request": "Build private portal", "analyse_immediately": False}).json()["project"]["id"]
    p_f2 = client.post("/api/projects", headers=f2_h, json={"title": "F2 Private Project", "customer_name": "Other", "category": "website_development", "initial_request": "Other project", "analyse_immediately": False}).json()["project"]["id"]

    # Invite & join C1 ONLY on p_shared
    inv = client.post(f"/api/projects/{p_shared}/invitations", headers=f1_h, json={"recipient_email": f"c1_{tag}@example.com"}).json()
    acc = client.post(f"/api/invitations/{inv['token']}/accept", headers=c1_h, json={"email": f"c1_{tag}@example.com", "full_name": "Customer One", "password": "Password123!"})
    assert acc.status_code == 200

    # F1 adds freelancer-only note + simulation with internal hourly_rate/labor_cost on p_shared
    client.post(f"/api/projects/{p_shared}/sources", headers=f1_h, data={"title": "Internal Rate Card", "source_type": "text", "content_text": "SECRET_INTERNAL_MARGIN_42_PERCENT", "visibility": "freelancer_only"})
    client.post(f"/api/projects/{p_shared}/comments", headers=f1_h, json={"content": "PRIVATE_MARGIN_NOTE_99", "comment_type": "private_note", "visibility": "freelancer_only"})
    client.post(
        f"/api/projects/{p_shared}/simulations",
        headers=f1_h,
        json={"title": "Add Booking", "change_prompt": "Add booking form", "hourly_rate": "95.00", "baseline_budget": "1200.00", "proposed_customer_price": "1500.00", "task_overrides": [{"operation": "add", "task_key": "sim_bk", "title": "Booking Form", "effort_hours": "8.0"}]},
    )

    # Customer dashboard & list ONLY return p_shared with my_role == "customer" (zero freelancer-labelled projects!)
    c_ov = client.get("/api/dashboard/overview", headers=c1_h)
    assert c_ov.status_code == 200
    assert c_ov.headers.get("cache-control", "").startswith("no-store")
    c_projs = c_ov.json()["projects"]
    assert [p["id"] for p in c_projs] == [p_shared]
    assert all(p["my_role"] == "customer" for p in c_projs)
    assert c_ov.json()["stats"]["total_projects"] == 1
    assert [p["id"] for p in client.get("/api/projects", headers=c1_h).json()] == [p_shared]

    # Freelancer dashboard returns ONLY F1's own projects as freelancer
    f1_ids = {p["id"] for p in client.get("/api/dashboard/overview", headers=f1_h).json()["projects"]}
    assert f1_ids == {p_shared, p_priv}
    assert p_f2 not in f1_ids

    # Unauthorized cross-project / role checks MUST return 403
    assert client.get(f"/api/projects/{p_priv}", headers=c1_h).status_code == 403
    assert client.get(f"/api/projects/{p_f2}", headers=c1_h).status_code == 403
    assert client.get(f"/api/projects/{p_f2}", headers=f1_h).status_code == 403
    assert client.get(f"/api/projects/{p_shared}/invitations", headers=c1_h).status_code == 403

    # Customer cannot see freelancer-only sources, comments, BriefDNA nodes, or internal rates/labor costs
    assert "SECRET_INTERNAL_MARGIN_42_PERCENT" not in client.get(f"/api/projects/{p_shared}", headers=c1_h).text
    assert "PRIVATE_MARGIN_NOTE_99" not in client.get(f"/api/projects/{p_shared}/comments", headers=c1_h).text
    dna_c = client.get(f"/api/projects/{p_shared}/briefdna", headers=c1_h).json()
    assert all(n["visibility"] == "shared" for n in dna_c["nodes"])

    sims_c = client.get(f"/api/projects/{p_shared}/simulations", headers=c1_h).json()
    assert len(sims_c) == 1
    assert sims_c[0]["hourly_rate"] is None
    assert "labor_cost" not in sims_c[0]["calculation"]["proposed"]
    assert "additional_labor_cost" not in sims_c[0]["calculation"]["financial_breakdown"]
    assert sims_c[0]["calculation"]["financial_breakdown"]["proposed_customer_price"] == "1500.00"

    sims_f = client.get(f"/api/projects/{p_shared}/simulations", headers=f1_h).json()
    assert sims_f[0]["hourly_rate"] == "95.00"
    assert sims_f[0]["calculation"]["financial_breakdown"]["additional_labor_cost"] == "760.00"
