"""End-to-end API tests: Auth, Secure Invitations, Cross-Project Isolation, Brief Versioning, Tasks, Changes."""

from __future__ import annotations

import os
import tempfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

# Point tests to an isolated temporary SQLite database before importing app
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["LLM_PROVIDER"] = "rule_based"

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()
from app.database import SessionLocal, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import Invitation  # noqa: E402
from app.security.auth import hash_token  # noqa: E402

init_db()
client = TestClient(app)


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_guest_analysis_without_login():
    r = client.post(
        "/api/analyse",
        json={
            "request_text": "Hi, I need a modern website for my cafe. Customers should see the menu and reserve tables. It should work on mobile, look premium and be completed ASAP."
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["project_category"] == "website_development"
    assert len(data["confirmed_requirements"]) >= 3
    assert len(data["unclear_requirements"]) >= 2
    assert len(data["missing_decisions"]) >= 4
    assert data["brief"]["budget"] == "To be confirmed"


def test_empty_request_rejected():
    r = client.post("/api/analyse", json={"request_text": "   "})
    assert r.status_code == 400


def test_full_freelancer_customer_collaboration_and_security():
    # 1. Register Freelancer A & Freelancer B (attacker / outsider)
    r_a = client.post(
        "/api/auth/register",
        json={"email": "freelancer_a@test.com", "full_name": "Prasheeta Freelancer", "password": "Password123!", "role": "freelancer"},
    )
    assert r_a.status_code == 201
    token_a = r_a.json()["access_token"]

    r_b = client.post(
        "/api/auth/register",
        json={"email": "outsider@test.com", "full_name": "Outsider User", "password": "Password123!", "role": "freelancer"},
    )
    assert r_b.status_code == 201
    token_b = r_b.json()["access_token"]

    # Invalid login rejected
    r_bad = client.post("/api/auth/login", json={"email": "freelancer_a@test.com", "password": "WrongPassword"})
    assert r_bad.status_code == 401

    # 2. Freelancer A creates project with immediate analysis
    r_proj = client.post(
        "/api/projects",
        headers=_auth_header(token_a),
        json={
            "title": "Bean & Bloom Cafe Website",
            "customer_name": "Aarav Mehta",
            "customer_email": "customer_cafe@test.com",
            "category": "website_development",
            "initial_request": "Hi, I need a modern website for my cafe. Customers should see the menu and reserve tables. We do not need online payments. It should work on mobile, look premium and be completed ASAP.",
            "analyse_immediately": True,
        },
    )
    assert r_proj.status_code == 201
    proj_id = r_proj.json()["project"]["id"]
    initial_readiness = r_proj.json()["project"]["readiness_score"]

    # 3. Cross-project authorization check: Outsider B MUST be blocked (403)
    assert client.get(f"/api/projects/{proj_id}", headers=_auth_header(token_b)).status_code == 403
    assert client.get(f"/api/projects/{proj_id}/requirements", headers=_auth_header(token_b)).status_code == 403
    assert client.post(f"/api/projects/{proj_id}/assistant", headers=_auth_header(token_b), json={"question": "What is the scope?"}).status_code == 403

    # 4. Freelancer A creates an invitation bound to customer_cafe@test.com
    r_inv = client.post(
        f"/api/projects/{proj_id}/invitations",
        headers=_auth_header(token_a),
        json={"recipient_email": "customer_cafe@test.com", "recipient_name": "Aarav Mehta"},
    )
    assert r_inv.status_code == 201
    raw_token = r_inv.json()["token"]
    inv_id = r_inv.json()["id"]

    # Verify DB does NOT store raw token in plaintext
    db = SessionLocal()
    inv_row = db.query(Invitation).filter(Invitation.id == inv_id).first()
    assert inv_row is not None
    assert inv_row.token_hash == hash_token(raw_token)
    assert raw_token not in inv_row.token_hash
    db.close()

    # Invalid token returns 404
    assert client.get("/api/invitations/totally-fake-token").status_code == 404

    # Wrong recipient email is blocked (403)
    r_wrong_email = client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": "wrong_person@test.com", "full_name": "Wrong Person", "password": "Password123!"},
    )
    assert r_wrong_email.status_code == 403

    # Correct recipient accepts invitation
    r_accept = client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": "customer_cafe@test.com", "full_name": "Aarav Mehta", "password": "CustomerPass123!"},
    )
    assert r_accept.status_code == 200
    token_cust = r_accept.json()["auth"]["access_token"]
    assert r_accept.json()["project_id"] == proj_id

    # Replay protection: reusing accepted token MUST fail (410)
    r_replay = client.post(
        f"/api/invitations/{raw_token}/accept",
        json={"email": "customer_cafe@test.com", "full_name": "Aarav Mehta", "password": "CustomerPass123!"},
    )
    assert r_replay.status_code == 410

    # Test revocation & expiry on second invitation
    r_inv2 = client.post(f"/api/projects/{proj_id}/invitations", headers=_auth_header(token_a), json={})
    inv2_token = r_inv2.json()["token"]
    inv2_id = r_inv2.json()["id"]
    assert client.delete(f"/api/invitations/{inv2_id}", headers=_auth_header(token_a)).status_code == 200
    assert client.get(f"/api/invitations/{inv2_token}").status_code == 410

    # Test expired invitation
    r_inv3 = client.post(f"/api/projects/{proj_id}/invitations", headers=_auth_header(token_a), json={})
    inv3_token = r_inv3.json()["token"]
    inv3_id = r_inv3.json()["id"]
    db = SessionLocal()
    inv3_row = db.query(Invitation).filter(Invitation.id == inv3_id).first()
    inv3_row.expires_at = datetime.now(timezone.utc) - timedelta(hours=2)
    db.commit()
    db.close()
    assert client.get(f"/api/invitations/{inv3_token}").status_code == 410

    # 5. Customer answers a clarification question -> readiness updates
    qs = client.get(f"/api/projects/{proj_id}/questions", headers=_auth_header(token_cust)).json()
    assert len(qs) >= 2
    r_ans = client.post(
        f"/api/questions/{qs[0]['id']}/answer",
        headers=_auth_header(token_cust),
        json={"answer_type": "custom", "answer_text": "Budget is $2,200 USD and launch by May 20, 2026. 4 pages: Home, Menu, Reservations, Contact. Staff approves reservations.", "rerun_analysis": True},
    )
    assert r_ans.status_code == 200
    assert r_ans.json()["readiness_score"] >= initial_readiness

    # 6. Mutual brief approval + approved version immutability
    briefs = client.get(f"/api/projects/{proj_id}/briefs", headers=_auth_header(token_a)).json()
    brief_v1_id = briefs[0]["id"]
    r_app_f = client.post(f"/api/briefs/{brief_v1_id}/approve", headers=_auth_header(token_a), json={"note": "Scope looks clear"})
    assert r_app_f.status_code == 200
    assert r_app_f.json()["status"] == "under_review"

    r_app_c = client.post(f"/api/briefs/{brief_v1_id}/approve", headers=_auth_header(token_cust), json={"note": "Agreed!"})
    assert r_app_c.status_code == 200
    assert r_app_c.json()["status"] == "approved"

    # Editing an approved brief MUST create a new version without mutating v1
    r_edit_approved = client.patch(
        f"/api/briefs/{brief_v1_id}",
        headers=_auth_header(token_a),
        json={"markdown_text": "# Updated Brief v2\nMinor wording tweak."},
    )
    assert r_edit_approved.status_code == 200
    assert r_edit_approved.json()["version_number"] == 2
    all_briefs = client.get(f"/api/projects/{proj_id}/briefs", headers=_auth_header(token_a)).json()
    v1_after = next(b for b in all_briefs if b["id"] == brief_v1_id)
    assert v1_after["status"] == "approved"

    # 7. Generate AI plan, update task status, verify real customer progress
    r_plan = client.post(f"/api/projects/{proj_id}/generate-plan", headers=_auth_header(token_a))
    assert r_plan.status_code == 201
    tasks = r_plan.json()["tasks"]
    assert len(tasks) >= 3

    r_upd = client.patch(f"/api/tasks/{tasks[0]['id']}", headers=_auth_header(token_a), json={"status": "completed"})
    assert r_upd.status_code == 200
    prog_cust = client.get(f"/api/projects/{proj_id}/progress", headers=_auth_header(token_cust)).json()
    assert prog_cust["completed_tasks"] == 1
    assert prog_cust["execution_progress_pct"] > 0

    # 8. Freelancer private notes must NOT leak to customer!
    client.post(
        f"/api/projects/{proj_id}/comments",
        headers=_auth_header(token_a),
        json={"content": "SECRET INTERNAL FREELANCER NOTE", "comment_type": "private_note", "visibility": "freelancer_only"},
    )
    client.post(
        f"/api/projects/{proj_id}/comments",
        headers=_auth_header(token_cust),
        json={"content": "Love the warm coffee palette!", "comment_type": "feedback", "visibility": "shared"},
    )
    cust_comments = client.get(f"/api/projects/{proj_id}/comments", headers=_auth_header(token_cust)).json()
    assert all("SECRET INTERNAL" not in c["content"] for c in cust_comments)
    assert any("warm coffee palette" in c["content"] for c in cust_comments)

    # 9. Scope Change Request comparing against approved baseline (online payments was excluded!)
    r_chg = client.post(
        f"/api/projects/{proj_id}/changes",
        headers=_auth_header(token_cust),
        json={"request_text": "Can we also add online payments for takeaway coffee orders?"},
    )
    assert r_chg.status_code == 201
    assert r_chg.json()["classification"] in {"contradictory_requirement", "new_requirement"}
    chg_id = r_chg.json()["id"]

    r_rev = client.post(
        f"/api/changes/{chg_id}/review",
        headers=_auth_header(token_a),
        json={"decision": "accepted", "reviewer_note": "Adding as v3 draft for mutual review", "create_revised_brief": True},
    )
    assert r_rev.status_code == 200
    assert r_rev.json()["resulting_brief_version_id"] is not None

    # 10. BriefAI Project Assistant returns grounded response
    r_asst = client.post(
        f"/api/projects/{proj_id}/assistant",
        headers=_auth_header(token_cust),
        json={"question": "What is the current progress?"},
    )
    assert r_asst.status_code == 200
    assert "completed" in r_asst.json()["answer"].lower()
