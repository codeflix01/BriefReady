"""Automated tests for Public Collaboration Links, Production Invite URLs,
Cross-Site Cookies, Token Persistence Across Restarts, and Zero Dev OTP Exposure.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import SessionLocal
from app.main import app
from app.models.entities import Invitation, Project


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _register_freelancer_and_project(client: TestClient) -> tuple[dict, str, str]:
    uid = uuid.uuid4().hex[:8]
    f_email = f"pub_fl_{uid}@example.com"
    c_email = f"pub_cu_{uid}@example.com"
    res = client.post(
        "/api/auth/register",
        json={
            "email": f_email,
            "full_name": "Public Freelancer",
            "password": "StrongPassword123!",
            "role": "freelancer",
        },
    )
    assert res.status_code == 201, res.text
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}
    pres = client.post(
        "/api/projects",
        headers=headers,
        json={
            "title": f"Collab Project {uid}",
            "customer_name": "Public Client",
            "customer_email": c_email,
            "category": "website_development",
            "initial_request": "Build a modern cafe website with menu and table booking.",
            "analyse_immediately": False,
        },
    )
    assert pres.status_code == 201, pres.text
    return headers, pres.json()["project"]["id"], c_email


def test_invitation_link_uses_public_https_origin_never_localhost(client: TestClient, monkeypatch):
    headers, project_id, c_email = _register_freelancer_and_project(client)

    # Case 1: Even if FRONTEND_URL is still default localhost, a public HTTPS Origin header produces a public HTTPS link
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    get_settings.cache_clear()
    res = client.post(
        f"/api/projects/{project_id}/invitations",
        headers={**headers, "Origin": "https://briefready-app.vercel.app"},
        json={"recipient_email": c_email, "recipient_name": "Public Client"},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["invite_url"].startswith("https://briefready-app.vercel.app/invite/")
    assert "localhost" not in data["invite_url"]
    assert "127.0.0.1" not in data["invite_url"]

    # Case 2: Configured public FRONTEND_URL is used even without an Origin header (e.g. direct API / server call)
    monkeypatch.setenv("FRONTEND_URL", "https://briefready.example.com")
    get_settings.cache_clear()
    res2 = client.post(
        f"/api/projects/{project_id}/invitations",
        headers=headers,
        json={"recipient_email": c_email},
    )
    assert res2.status_code == 201, res2.text
    assert res2.json()["invite_url"].startswith("https://briefready.example.com/invite/")
    get_settings.cache_clear()


def test_invitation_survives_restart_connects_same_project_no_duplicate_and_blocks_replay(client: TestClient):
    headers, project_id, c_email = _register_freelancer_and_project(client)

    db = SessionLocal()
    projects_before = db.query(Project).count()
    db.close()

    inv_res = client.post(
        f"/api/projects/{project_id}/invitations",
        headers={**headers, "Origin": "https://briefready-live.vercel.app"},
        json={"recipient_email": c_email, "recipient_name": "Public Client"},
    )
    assert inv_res.status_code == 201
    raw_token = inv_res.json()["token"]
    inv_id = inv_res.json()["id"]

    # Simulate backend process restart by clearing settings cache & using a brand-new TestClient session
    get_settings.cache_clear()
    with TestClient(app) as restarted_client:
        inspect = restarted_client.get(f"/api/invitations/{raw_token}")
        assert inspect.status_code == 200, inspect.text
        meta = inspect.json()
        assert meta["valid"] is True
        assert meta["project_id"] == project_id
        assert "dev_code" not in meta and "otp_code" not in meta

        # Accept invitation from independent customer session
        acc = restarted_client.post(
            f"/api/invitations/{raw_token}/accept",
            json={
                "email": c_email,
                "full_name": "Public Client",
                "password": "CustomerPassword123!",
            },
        )
        assert acc.status_code == 200, acc.text
        acc_data = acc.json()
        assert acc_data["project_id"] == project_id

        # Verify ZERO duplicate projects were created
        db = SessionLocal()
        projects_after = db.query(Project).count()
        db.close()
        assert projects_after == projects_before

        # Customer can access the exact same project_id via their new session token
        cust_headers = {"Authorization": f"Bearer {acc_data['auth']['access_token']}"}
        proj_detail = restarted_client.get(f"/api/projects/{project_id}", headers=cust_headers)
        assert proj_detail.status_code == 200
        assert proj_detail.json()["project"]["id"] == project_id
        assert proj_detail.json()["project"]["my_role"] == "customer"

        # Replay attack must be blocked (HTTP 410)
        replay = restarted_client.get(f"/api/invitations/{raw_token}")
        assert replay.status_code == 410

        # Also verify revocation and expiry enforcement on fresh tokens
        inv2 = restarted_client.post(
            f"/api/projects/{project_id}/invitations",
            headers=headers,
            json={"recipient_email": c_email},
        ).json()
        rev = restarted_client.delete(f"/api/invitations/{inv2['id']}", headers=headers)
        assert rev.status_code == 200
        assert restarted_client.get(f"/api/invitations/{inv2['token']}").status_code == 410

        inv3 = restarted_client.post(
            f"/api/projects/{project_id}/invitations",
            headers=headers,
            json={"recipient_email": c_email},
        ).json()
        db = SessionLocal()
        row = db.query(Invitation).filter(Invitation.id == inv3["id"]).first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
        db.close()
        assert restarted_client.get(f"/api/invitations/{inv3['token']}").status_code == 410
        assert inv_id != inv2["id"]


def test_production_never_exposes_dev_otp_and_enforces_smtp_otp_and_samesite_none(client: TestClient, monkeypatch):
    headers, project_id, c_email = _register_freelancer_and_project(client)

    inv_res = client.post(
        f"/api/projects/{project_id}/invitations",
        headers={**headers, "Origin": "https://briefready-live.vercel.app"},
        json={"recipient_email": c_email, "recipient_name": "Public Client"},
    )
    raw_token = inv_res.json()["token"]

    # Request OTP without SMTP configured: must NEVER return dev_code or otp_code
    otp_res = client.post(
        f"/api/invitations/{raw_token}/request-otp",
        json={"email": c_email},
    )
    assert otp_res.status_code == 200
    otp_body = otp_res.json()
    assert otp_body["email_delivery_mode"] == "smtp_not_configured"
    assert "dev_code" not in otp_body
    assert "otp_code" not in otp_body
    assert "code" not in otp_body

    # In production mode with SMTP configured, accepting without OTP must be rejected (403)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "a-very-strong-production-secret-key-at-least-48-chars-long")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_FROM", "noreply@example.com")
    get_settings.cache_clear()
    try:
        inspect = client.get(f"/api/invitations/{raw_token}")
        # Note: SECRET_KEY changed so create a fresh invite under the prod SECRET_KEY
        inv_prod = client.post(
            f"/api/projects/{project_id}/invitations",
            headers={"Authorization": headers["Authorization"], "Origin": "https://briefready-live.vercel.app"},
            json={"recipient_email": c_email},
        )
        # Existing dev-signed session token is rejected after SECRET_KEY rotation (expected!)
        assert inv_prod.status_code == 401
        assert inspect.status_code == 404

        # Register under prod SECRET_KEY and verify SameSite=None; Secure cookie + strict OTP enforcement
        uid = uuid.uuid4().hex[:8]
        p_fl = client.post(
            "/api/auth/register",
            json={
                "email": f"prod_fl_{uid}@example.com",
                "full_name": "Prod Freelancer",
                "password": "StrongPassword123!",
                "role": "freelancer",
            },
        )
        assert p_fl.status_code == 201
        set_cookie = p_fl.headers.get("set-cookie", "").lower()
        assert "samesite=none" in set_cookie
        assert "secure" in set_cookie
        assert "httponly" in set_cookie

        p_headers = {"Authorization": f"Bearer {p_fl.json()['access_token']}"}
        p_proj = client.post(
            "/api/projects",
            headers=p_headers,
            json={
                "title": f"Prod Project {uid}",
                "customer_name": "Prod Client",
                "customer_email": f"prod_cu_{uid}@example.com",
                "category": "website_development",
                "initial_request": "Build a secure landing page with contact form.",
                "analyse_immediately": False,
            },
        ).json()["project"]["id"]
        p_inv = client.post(
            f"/api/projects/{p_proj}/invitations",
            headers={**p_headers, "Origin": "https://briefready-prod.vercel.app"},
            json={"recipient_email": f"prod_cu_{uid}@example.com"},
        ).json()
        assert p_inv["invite_url"].startswith("https://briefready-prod.vercel.app/invite/")

        p_inspect = client.get(f"/api/invitations/{p_inv['token']}").json()
        assert p_inspect["email_otp_enabled"] is True
        assert p_inspect["email_otp_required"] is True

        p_acc_no_otp = client.post(
            f"/api/invitations/{p_inv['token']}/accept",
            json={
                "email": f"prod_cu_{uid}@example.com",
                "full_name": "Prod Client",
                "password": "CustomerPassword123!",
            },
        )
        assert p_acc_no_otp.status_code == 403
        assert "otp" in p_acc_no_otp.json()["detail"].lower()
    finally:
        get_settings.cache_clear()
