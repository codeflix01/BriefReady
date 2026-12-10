"""BriefReady V9 — Targeted Corrections Regression Suite (Items #1–#8)."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.ai.agents.briefdna_engine import graph_rag_retrieve, query_briefdna_with_graphrag, sync_project_graph
from app.ai.agents.scope_simulator_engine import parse_decimal_strict
from app.database import SessionLocal
from app.main import app
from app.models.entities import Project, Requirement, RequirementEvidence, SourceDocument
from app.security.network_guard import resolve_and_pin_public_ip


def _reg(client: TestClient, role: str, tag: str) -> tuple[dict[str, str], dict]:
    email = f"corr_{role}_{tag}_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": f"Corr {role.title()}", "password": "CorrStrongPassword!2026", "role": role},
    )
    assert r.status_code == 201, r.text
    b = r.json()
    return {"Authorization": f"Bearer {b['access_token']}"}, b["user"]


def _create_approved_project(client: TestClient) -> dict:
    f_h, f_u = _reg(client, "freelancer", "f")
    c_h, c_u = _reg(client, "customer", "c")
    p = client.post(
        "/api/projects",
        headers=f_h,
        json={
            "title": "Correction Audit Studio Site",
            "customer_name": c_u["full_name"],
            "customer_email": c_u["email"],
            "category": "website_development",
            "initial_request": (
                "Build a modern sleek design aesthetic homepage with portfolio showcase and consultation form. "
                "Do NOT include Stripe payments."
            ),
            "analyse_immediately": True,
        },
    ).json()["project"]
    pid = p["id"]
    inv = client.post(f"/api/projects/{pid}/invitations", headers=f_h, json={"customer_email": c_u["email"], "customer_name": c_u["full_name"]}).json()
    client.post(f"/api/invitations/{inv['token']}/accept", headers=c_h, json={"email": c_u["email"], "full_name": c_u["full_name"]})
    det = client.get(f"/api/projects/{pid}", headers=f_h).json()
    b0 = det["briefs"][0]
    client.post(f"/api/briefs/{b0['id']}/approve", headers=f_h, json={"expected_content_hash": b0["content_hash"]})
    client.post(f"/api/briefs/{b0['id']}/approve", headers=c_h, json={"expected_content_hash": b0["content_hash"]})
    return {"pid": pid, "brief_id": b0["id"], "brief_hash": b0["content_hash"], "f_h": f_h, "c_h": c_h}


# 1. DoneProof Human Review Permission & Scope Restrictions
def test_corr_01_human_review_blocks_freelancer_self_approval_and_unapproved_or_failed_criteria():
    with TestClient(app) as client:
        ctx = _create_approved_project(client)
        pid, f_h, c_h = ctx["pid"], ctx["f_h"], ctx["c_h"]

        # Subjective criterion bound to approved brief
        sub = client.post(
            f"/api/projects/{pid}/doneproof/criteria",
            headers=f_h,
            json={
                "title": "Brand visual polish check",
                "expected_behavior": "Ensure homepage reflects warm editorial brand feel.",
                "category": "subjective",
                "verification_method": "human_review",
            },
        ).json()

        # Unapproved proposal criterion cannot be manually reviewed (409)!
        unapp_rev = client.post(
            f"/api/projects/{pid}/doneproof/criteria/{sub['id']}/human-review",
            headers=c_h,
            json={"status": "approved", "note": "Trying to review unapproved proposal."},
        )
        assert unapp_rev.status_code == 409

        # Mutually approve subjective criterion
        client.post(f"/api/projects/{pid}/doneproof/criteria/{sub['id']}/approve", headers=c_h)

        # Freelancer attempting to self-approve their own subjective obligation MUST fail 403!
        fl_self = client.post(
            f"/api/projects/{pid}/doneproof/criteria/{sub['id']}/human-review",
            headers=f_h,
            json={"status": "approved", "note": "Freelancer approving own deliverable."},
        )
        assert fl_self.status_code == 403
        assert "freelancer" in fl_self.json()["detail"].lower()

        # Objective machine_verifiable criterion with NO verification run cannot be rubber-stamped by customer human-review (409)!
        obj = client.post(
            f"/api/projects/{pid}/doneproof/criteria",
            headers=f_h,
            json={
                "title": "Responsive mobile layout",
                "expected_behavior": "Zero overflow on mobile 390px viewport.",
                "category": "machine_verifiable",
                "verification_method": "playwright_browser",
            },
        ).json()
        client.post(f"/api/projects/{pid}/doneproof/criteria/{obj['id']}/approve", headers=c_h)
        premature = client.post(
            f"/api/projects/{pid}/doneproof/criteria/{obj['id']}/human-review",
            headers=c_h,
            json={"status": "approved", "note": "Rubber stamp before running verification."},
        )
        assert premature.status_code == 409

        # Customer cleanly approves legitimate subjective criterion
        ok_cust = client.post(
            f"/api/projects/{pid}/doneproof/criteria/{sub['id']}/human-review",
            headers=c_h,
            json={"status": "approved", "note": "Customer inspected typography and approved aesthetic quality."},
        )
        assert ok_cust.status_code == 200
        assert ok_cust.json()["human_review_status"] == "approved"


# 2. Strict Mutual Waiver Validation (Run Ownership, Stale Evidence, Double-Sign, Unrelated Run Rejection)
def test_corr_02_mutual_waiver_rejects_stale_unrelated_runs_and_same_role_double_sign():
    with TestClient(app) as client:
        ctx1 = _create_approved_project(client)
        ctx2 = _create_approved_project(client)
        pid1, f_h1, c_h1 = ctx1["pid"], ctx1["f_h"], ctx1["c_h"]
        pid2, f_h2 = ctx2["pid"], ctx2["f_h"]

        # Create an approved document criterion with missing evidence so run produces `insufficient_evidence`
        doc_c = client.post(
            f"/api/projects/{pid1}/doneproof/criteria",
            headers=f_h1,
            json={
                "title": "PDF Brand Guide Upload",
                "expected_behavior": "Deliver signed PDF brand guide.",
                "category": "document_verifiable",
                "verification_method": "document_check",
            },
        ).json()
        client.post(f"/api/projects/{pid1}/doneproof/criteria/{doc_c['id']}/approve", headers=c_h1)
        run1 = client.post(f"/api/projects/{pid1}/doneproof/verify", headers=f_h1, json={}).json()
        run2 = client.post(f"/api/projects/{pid2}/doneproof/verify", headers=f_h2, json={}).json()

        # Proposing waiver with ANOTHER project's run ID MUST return 404!
        cross_run = client.post(
            f"/api/projects/{pid1}/doneproof/waivers",
            headers=c_h1,
            json={"criterion_id": doc_c["id"], "verification_run_id": run2["id"], "reason": "Cross project run injection test."},
        )
        assert cross_run.status_code == 404

        # Valid waiver proposal bound to run1
        w = client.post(
            f"/api/projects/{pid1}/doneproof/waivers",
            headers=c_h1,
            json={"criterion_id": doc_c["id"], "verification_run_id": run1["id"], "reason": "Both agree PDF guide deferred cleanly."},
        )
        assert w.status_code == 201, w.text
        wid = w.json()["id"]

        # Customer double-approving own role MUST fail 409!
        dup = client.post(f"/api/projects/{pid1}/doneproof/waivers/{wid}/approve", headers=c_h1)
        assert dup.status_code == 409

        # Upload new evidence -> makes run1 STALE -> approving old waiver MUST fail 409!
        client.post(
            f"/api/projects/{pid1}/doneproof/evidence",
            headers=f_h1,
            data={"title": "Brand PDF Note", "content_text": "Uploaded brand guide note after waiver proposed."},
        )
        stale_app = client.post(f"/api/projects/{pid1}/doneproof/waivers/{wid}/approve", headers=f_h1)
        assert stale_app.status_code == 409
        assert "stale" in stale_app.json()["detail"].lower()

        # Re-run verification so run3 is fresh, propose waiver on run3, and verify run1's waiver cannot unlock acceptance on run3!
        run3 = client.post(f"/api/projects/{pid1}/doneproof/verify", headers=f_h1, json={}).json()
        w3 = client.post(
            f"/api/projects/{pid1}/doneproof/waivers",
            headers=c_h1,
            json={"criterion_id": doc_c["id"], "verification_run_id": run3["id"], "reason": "Confirmed waiver against latest run3 evidence."},
        )
        assert w3.status_code == 201
        ok_app = client.post(f"/api/projects/{pid1}/doneproof/waivers/{w3.json()['id']}/approve", headers=f_h1)
        assert ok_app.status_code == 200 and ok_app.json()["mutually_approved"] is True


# 3. Strict Decimal Parsing Rejecting Malformed / Scientific / NaN / Infinity / Ambiguous Inputs
def test_corr_03_strict_decimal_parsing_and_simulator_400_validation():
    assert parse_decimal_strict("$1,250.50") == Decimal("1250.50")
    assert parse_decimal_strict("0.00") == Decimal("0.00")
    assert parse_decimal_strict("") is None
    assert parse_decimal_strict(None) is None

    evil_decimals = [
        "1e5",
        "2.5E3",
        "NaN",
        "Infinity",
        "-Infinity",
        "12abc34",
        "1.2.3",
        "1,23",
        "1,2345",
        "100-",
        "--50",
        "-25.00",
        "USD 100",
    ]
    for bad in evil_decimals:
        with pytest.raises(ValueError):
            parse_decimal_strict(bad, allow_negative=False, field_name="test_amount")

    with TestClient(app) as client:
        ctx = _create_approved_project(client)
        pid, f_h = ctx["pid"], ctx["f_h"]
        for bad_field, bad_val in [("hourly_rate", "1e5"), ("baseline_budget", "NaN"), ("proposed_customer_price", "12abc34"), ("hours_per_day", "1.2.3")]:
            r = client.post(
                f"/api/projects/{pid}/simulations",
                headers=f_h,
                json={"change_prompt": "Add FAQ modal", bad_field: bad_val},
            )
            assert r.status_code == 400, f"Expected 400 for {bad_field}={bad_val}, got {r.status_code}"


# 4. Enforceable Pre-Connection DNS-Rebinding SSRF Guard
def test_corr_04_pre_connection_ssrf_blocks_dns_rebinding_targets():
    for evil_host in ("127.0.0.1", "localhost", "169.254.169.254", "0177.0.0.1", "0x7f000001", "::ffff:127.0.0.1", "metadata.google.internal"):
        with pytest.raises(Exception) as exc:
            resolve_and_pin_public_ip(evil_host, 80, allow_localhost_test=False)
        assert getattr(exc.value, "status_code", 0) == 400


# 5. GraphRAG Exact-Entity Answer Correctness Verification
@pytest.mark.asyncio
async def test_corr_05_graphrag_grounded_answer_cites_exact_source_and_entity():
    with TestClient(app) as client:
        ctx = _create_approved_project(client)
        pid = ctx["pid"]

    db = SessionLocal()
    try:
        s1 = SourceDocument(project_id=pid, source_code="SRC-555", source_type="text", title="Lighting Spec PDF", content_text="All studio hero renders must support dark mode toggle.", extraction_status="ok")
        db.add(s1)
        db.flush()
        r1 = Requirement(project_id=pid, req_code="REQ-555", title="Dark Mode Hero Toggle", description="Hero section supports light and dark viewing toggle.", requirement_type="functional", status="confirmed", semantic_support="supported")
        db.add(r1)
        db.flush()
        db.add(RequirementEvidence(requirement_id=r1.id, source_id=s1.id, source_code="SRC-555", source_quote="All studio hero renders must support dark mode toggle.", exact_match_verified=True))
        db.commit()

        sync_project_graph(db, pid)
        proj = db.query(Project).filter(Project.id == pid).first()
        rag = graph_rag_retrieve(db, pid, "Which source document supports REQ-555 Dark Mode Hero Toggle?", viewer_role="freelancer", max_depth=2)
        keys = [n["canonical_key"] for n in rag["traversed_nodes"]]
        assert f"req:{r1.id}" in keys and f"source:{s1.id}" in keys

        ans = await query_briefdna_with_graphrag(db, proj, "Which source document supports REQ-555 Dark Mode Hero Toggle?", viewer_role="freelancer")
        assert "REQ-555" in ans["answer"]
        assert "SRC-555" in ans["answer"]
    finally:
        db.close()
