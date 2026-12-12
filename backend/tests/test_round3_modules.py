"""Comprehensive Round 3 Module & Integrity Tests: BriefDNA, Scope Simulator, DoneProof, and Judge Demo."""

from __future__ import annotations

from decimal import Decimal
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.ai.agents.scope_simulator_engine import compute_cpm_schedule, parse_decimal_strict
from app.main import app


def _register_and_login(client: TestClient, role: str, prefix: str) -> tuple[str, dict]:
    email = f"{prefix}.{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "full_name": f"{prefix.title()} User",
            "password": "StrongPassword123!",
            "role": role,
        },
    )
    assert r.status_code == 201, r.text
    data = r.json()
    return data["access_token"], data["user"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.parametrize("bad_val", ["NaN", "Infinity", "-Infinity", "1e4", "-5", "$120", "1,200", "abc", True, None])
def test_strict_decimal_parsing_rejects_malformed_inputs(bad_val):
    with pytest.raises(HTTPException) as exc:
        parse_decimal_strict(bad_val, "hourly_rate", min_val=Decimal("0"))
    assert exc.value.status_code == 400


def test_cpm_schedule_topological_and_cycle_rejection():
    tasks = [
        {"id": "T1", "title": "Schema", "hours": Decimal("6.00"), "depends_on": []},
        {"id": "T2", "title": "API", "hours": Decimal("12.00"), "depends_on": ["T1"]},
        {"id": "T3", "title": "Copywriting", "hours": Decimal("6.00"), "depends_on": []},
        {"id": "T4", "title": "QA", "hours": Decimal("6.00"), "depends_on": ["T2", "T3"]},
    ]
    res = compute_cpm_schedule(
        tasks,
        team_size=1,
        daily_capacity_hours=Decimal("6.00"),
        hourly_rate=Decimal("50.00"),
        buffer_pct=Decimal("10.00"),
    )
    assert res["critical_path_task_ids"] == ["T1", "T2", "T4"]
    # T1(1d) + T2(2d) + T4(1d) = 4.00d critical, total work 30h / 6h = 5.00d pool * 1.10 buffer = 5.50d
    assert res["buffered_duration_days"] == "5.50"
    assert res["total_cost"] == "1650.00"

    # Inject circular dependency T1 -> T4
    cyclic_tasks = [
        {"id": "T1", "title": "Schema", "hours": Decimal("6.00"), "depends_on": ["T4"]},
        {"id": "T2", "title": "API", "hours": Decimal("6.00"), "depends_on": ["T1"]},
        {"id": "T4", "title": "QA", "hours": Decimal("6.00"), "depends_on": ["T2"]},
    ]
    with pytest.raises(HTTPException) as exc:
        compute_cpm_schedule(
            cyclic_tasks,
            team_size=1,
            daily_capacity_hours=Decimal("6.00"),
            hourly_rate=Decimal("50.00"),
            buffer_pct=Decimal("0"),
        )
    assert exc.value.status_code == 400
    assert "circular" in exc.value.detail.lower()


def test_end_to_end_round3_briefdna_simulator_doneproof_lifecycle():
    client = TestClient(app)

    # 1. Judge Demo Workspace creates an isolated workspace with both roles
    demo_r = client.post("/api/demo/judge-workspace")
    assert demo_r.status_code == 201, demo_r.text
    demo = demo_r.json()
    pid = demo["project_id"]
    fl_token = demo["access_token"]
    cu_creds = demo["customer_demo_credentials"]

    # Login customer separately without reusing freelancer cookie state
    cu_client = TestClient(app)
    cu_login = cu_client.post("/api/auth/login", json={"email": cu_creds["email"], "password": cu_creds["password"]})
    assert cu_login.status_code == 200, cu_login.text
    cu_token = cu_login.json()["access_token"]

    # Create a completely separate unrelated project to assert zero cross-project leakage
    other_fl_token, _ = _register_and_login(client, "freelancer", "otherfl")
    other_proj = client.post(
        "/api/projects",
        headers=_headers(other_fl_token),
        json={
            "title": "Secret Fintech App",
            "customer_name": "Fintech Client",
            "category": "software_development",
            "initial_request": "Build an ultra secret banking gateway with biometric passkeys by August 30, 2026.",
            "analyse_immediately": True,
        },
    ).json()["project"]

    # Add a freelancer-private task to the demo project to verify BriefDNA hides private tasks from customer
    priv_task = client.post(
        f"/api/projects/{pid}/tasks",
        headers=_headers(fl_token),
        json={
            "title": "Internal freelancer margin audit task",
            "description": "Private overhead item",
            "customer_visible": False,
            "priority": "low",
            "weight": 0.5,
        },
    )
    assert priv_task.status_code == 201

    # 2. BriefDNA verification: rebuild, check cross-source conflict, verify privacy & project isolation
    rebuilt = client.post(f"/api/projects/{pid}/briefdna/rebuild", headers=_headers(fl_token))
    assert rebuilt.status_code == 200
    dna_fl = rebuilt.json()
    assert dna_fl["stats"]["total_nodes"] >= 8
    assert dna_fl["stats"]["open_cross_conflicts"] >= 1
    assert any("Internal freelancer margin audit task" in n["label"] for n in dna_fl["nodes"])

    dna_cu = cu_client.get(f"/api/projects/{pid}/briefdna", headers=_headers(cu_token)).json()
    assert not any("Internal freelancer margin audit task" in n["label"] for n in dna_cu["nodes"])

    # Cross-project GraphRAG isolation check
    q_res = client.post(
        f"/api/projects/{pid}/briefdna/query",
        headers=_headers(fl_token),
        json={"query": "biometric banking gateway fintech"},
    )
    assert q_res.status_code == 200
    assert not any("biometric" in n["label"].lower() for n in q_res.json()["nodes"])

    # Resolve cross-document conflict
    conflict_id = dna_fl["cross_conflicts"][0]["id"]
    conf_res = client.post(
        f"/api/projects/{pid}/briefdna/conflicts/{conflict_id}/resolve",
        headers=_headers(fl_token),
        json={"action": "resolve", "note": "Confirmed July 20, 2026 baseline with customer."},
    )
    assert conf_res.status_code == 200
    assert conf_res.json()["status"] == "resolved"

    # 3. Scope Simulator: run what-if simulation, check customer privacy redaction & stale baseline enforcement
    sim_create = client.post(
        f"/api/projects/{pid}/simulations",
        headers=_headers(fl_token),
        json={
            "name": "Fast 2-Dev Simulation",
            "scenario_type": "team_scaling",
            "team_size": 2,
            "daily_capacity_hours": 6,
            "customer_quoted_rate_per_hour": 60,
            "freelancer_internal_rate_per_hour": 30,
            "buffer_pct": 10,
            "share_with_customer": True,
        },
    )
    assert sim_create.status_code == 201, sim_create.text
    sim_data = sim_create.json()
    assert "freelancer_internal_rate_per_hour" in sim_data
    assert sim_data["internal_cost_estimate"] is not None

    cu_sims = cu_client.get(f"/api/projects/{pid}/simulations", headers=_headers(cu_token)).json()["simulations"]
    assert len(cu_sims) >= 1
    assert all("freelancer_internal_rate_per_hour" not in s for s in cu_sims)
    assert all("internal_cost_estimate" not in s for s in cu_sims)

    # Modify a task -> old simulation must become stale and reject sharing (409)
    t_update = client.post(
        f"/api/projects/{pid}/tasks",
        headers=_headers(fl_token),
        json={"title": "Added security header hardening", "description": "CSP setup", "customer_visible": True},
    )
    assert t_update.status_code == 201
    share_stale = client.post(f"/api/simulations/{sim_data['id']}/share", headers=_headers(fl_token))
    assert share_stale.status_code == 409

    # 4. DoneProof strict workflow + RBAC + waiver + final acceptance checks
    # Unapproved project must block DoneProof derivation (409)
    unapproved_dp = client.post(f"/api/projects/{other_proj['id']}/doneproof/derive", headers=_headers(other_fl_token), json={})
    assert unapproved_dp.status_code == 409

    # Demo project has mutually approved brief -> inspect criteria
    dp_state = client.get(f"/api/projects/{pid}/doneproof", headers=_headers(fl_token)).json()
    assert dp_state["ready_for_doneproof"] is True
    assert len(dp_state["criteria"]) >= 3
    first_crit = dp_state["criteria"][0]

    # Freelancer self-approval of criterion MUST return 403 Forbidden
    fl_approve = client.post(
        f"/api/projects/{pid}/doneproof/criteria/{first_crit['id']}/review",
        headers=_headers(fl_token),
        json={"action": "approve", "note": "Trying to self-approve"},
    )
    assert fl_approve.status_code == 403

    # Upload rich evidence note matching deliverables & run verification
    ev_upload = client.post(
        f"/api/projects/{pid}/doneproof/evidence",
        headers=_headers(fl_token),
        data={"evidence_note": "Delivered responsive cafe website with seasonal menu showcase and table reservation inquiry form. Excluded checkout."},
    )
    assert ev_upload.status_code == 200
    ev_id = ev_upload.json()["id"]

    verify_res = client.post(
        f"/api/projects/{pid}/doneproof/verify",
        headers=_headers(fl_token),
        json={"evidence_id": ev_id},
    )
    assert verify_res.status_code == 200
    dp_after_verify = verify_res.json()
    run_id = dp_after_verify["runs"][0]["id"]

    # Ensure unverified criteria block customer final acceptance with 409
    pending_or_unavail = [
        c for c in dp_after_verify["criteria"] if c["status"] not in {"passed", "waived", "human_approved"}
    ]
    if pending_or_unavail:
        premature = cu_client.post(
            f"/api/projects/{pid}/doneproof/accept",
            headers=_headers(cu_token),
            json={"verification_run_id": run_id, "customer_decision": "accepted", "decision_note": "Early accept"},
        )
        assert premature.status_code == 409

        # Resolve remaining criteria cleanly via Customer review + Mutual waiver
        target_crit = pending_or_unavail[0]
        waive_prop = client.post(
            f"/api/projects/{pid}/doneproof/waivers",
            headers=_headers(fl_token),
            json={"criterion_id": target_crit["id"], "verification_run_id": run_id, "reason": "Verified via live walkthrough."},
        )
        assert waive_prop.status_code == 200
        waiver_id = waive_prop.json()["waivers"][0]["id"]

        # Same freelancer account attempting to double-approve mutual waiver MUST be blocked (403)
        self_double = client.post(
            f"/api/projects/{pid}/doneproof/waivers/{waiver_id}/respond",
            headers=_headers(fl_token),
            json={"decision": "approve"},
        )
        assert self_double.status_code == 403

        # Customer approves mutual waiver cleanly
        cu_waive = cu_client.post(
            f"/api/projects/{pid}/doneproof/waivers/{waiver_id}/respond",
            headers=_headers(cu_token),
            json={"decision": "approve"},
        )
        assert cu_waive.status_code == 200

        # Customer approves any remaining non-passed criteria
        for rem in pending_or_unavail[1:]:
            r_rev = cu_client.post(
                f"/api/projects/{pid}/doneproof/criteria/{rem['id']}/review",
                headers=_headers(cu_token),
                json={"action": "approve", "note": "Customer confirmed delivery"},
            )
            assert r_rev.status_code == 200

    # Now final customer acceptance succeeds cleanly!
    final_acc = cu_client.post(
        f"/api/projects/{pid}/doneproof/accept",
        headers=_headers(cu_token),
        json={"verification_run_id": run_id, "customer_decision": "accepted", "decision_note": "All acceptance criteria satisfied."},
    )
    assert final_acc.status_code == 200
    assert final_acc.json()["final_acceptances"][0]["customer_decision"] == "accepted"

    # Unresolvable domain rejected pre-connection by DNS/SSRF guard (400), and missing evidence yields honest verification_unavailable
    bad_verify = client.post(
        f"/api/projects/{pid}/doneproof/verify",
        headers=_headers(fl_token),
        json={"target_url": "https://nonexistent.invalid-briefready-domain.example"},
    )
    assert bad_verify.status_code == 400

    empty_verify = client.post(
        f"/api/projects/{pid}/doneproof/verify",
        headers=_headers(fl_token),
        json={},
    )
    assert empty_verify.status_code == 200
    assert empty_verify.json()["runs"][0]["overall_status"] == "verification_unavailable"
