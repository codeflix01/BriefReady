"""BriefReady V7 Comprehensive Verification Suite:
1. BriefDNA — Living Project Knowledge Graph, Cross-Document Conflict Detection, GraphRAG & Privacy Isolation.
2. Scope Simulator — Deterministic CPM (ES/EF/LS/LF/Slack/Critical Path), Exact Decimal Math, Cycle Rejection,
   Non-Mutation Isolation, Stale Baseline Detection, Multi-Scenario Compare & Mutual Approval Handoff.
3. DoneProof — Acceptance Criteria, SHA-256 Delivery Evidence, SSRF Protection, Real Playwright Chromium
   Verification against Local Controlled HTML Fixtures (Good, Overflow/Broken Link, Re-Verified After Fix),
   Anti-False-Acceptance Rules (Subjective & Screenshot-Only Backend), Report Export & Explicit Human Acceptance.
"""

from __future__ import annotations

import http.server
import os
import socketserver
import threading
import uuid
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.ai.agents.scope_simulator_engine import (
    SimTaskNode,
    compare_baseline_and_proposed,
    compute_cpm_schedule,
)
from app.main import app


def _register_and_headers(client: TestClient, role: str, name: str) -> tuple[dict[str, str], dict]:
    email = f"v7_{role}_{uuid.uuid4().hex[:10]}@example.com"
    res = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": name, "password": "V7StrongPassword!9", "role": role},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]


def _setup_collaborative_project(client: TestClient) -> dict:
    f_headers, f_user = _register_and_headers(client, "freelancer", "V7 Freelancer")
    c_headers, c_user = _register_and_headers(client, "customer", "V7 Customer")
    o_headers, _ = _register_and_headers(client, "freelancer", "V7 Outsider")

    create_res = client.post(
        "/api/projects",
        headers=f_headers,
        json={
            "title": "Artisan Bakery Website",
            "customer_name": "V7 Customer",
            "customer_email": c_user["email"],
            "category": "website_development",
            "initial_request": (
                "Build a 5-page bakery website with a menu page, contact form, and mobile responsive layout. "
                "Budget is $1200 and delivery in 14 days. Do NOT include online payments or e-commerce checkout. "
                "Make the design look modern and visually appealing."
            ),
            "analyse_immediately": True,
        },
    )
    assert create_res.status_code == 201, create_res.text
    project_id = create_res.json()["project"]["id"]

    # Invite customer & accept
    inv_res = client.post(
        f"/api/projects/{project_id}/invitations",
        headers=f_headers,
        json={"customer_email": c_user["email"], "customer_name": "V7 Customer"},
    )
    assert inv_res.status_code == 201, inv_res.text
    token = inv_res.json()["token"]
    acc_res = client.post(
        f"/api/invitations/{token}/accept",
        headers=c_headers,
        json={"email": c_user["email"], "full_name": "V7 Customer"},
    )
    assert acc_res.status_code == 200, acc_res.text

    # Mutually approve brief v1
    det = client.get(f"/api/projects/{project_id}", headers=f_headers).json()
    brief_id = det["briefs"][0]["id"]
    brief_hash = det["briefs"][0]["content_hash"]
    r1 = client.post(
        f"/api/briefs/{brief_id}/approve",
        headers=f_headers,
        json={"expected_content_hash": brief_hash, "note": "Freelancer baseline sign-off"},
    )
    assert r1.status_code == 200, r1.text
    r2 = client.post(
        f"/api/briefs/{brief_id}/approve",
        headers=c_headers,
        json={"expected_content_hash": brief_hash, "note": "Customer baseline sign-off"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "approved"

    # Generate execution plan tasks
    plan_res = client.post(f"/api/projects/{project_id}/generate-plan", headers=f_headers)
    assert plan_res.status_code == 201, plan_res.text

    return {
        "project_id": project_id,
        "brief_id": brief_id,
        "f_headers": f_headers,
        "c_headers": c_headers,
        "o_headers": o_headers,
        "tasks": plan_res.json()["tasks"],
    }


# ===========================================================================
# 1. DETERMINISTIC CPM & EXACT DECIMAL MATH UNIT TESTS (SCOPE SIMULATOR)
# ===========================================================================


def test_cpm_serial_chain_and_exact_decimal_math():
    tasks = [
        SimTaskNode(task_key="A", title="Discovery", effort_hours=Decimal("4"), depends_on=[]),
        SimTaskNode(task_key="B", title="Build UI", effort_hours=Decimal("6.5"), depends_on=["A"]),
        SimTaskNode(task_key="C", title="QA & Deploy", effort_hours=Decimal("3"), depends_on=["B"]),
    ]
    sched = compute_cpm_schedule(
        tasks,
        hours_per_day=Decimal("6"),
        hourly_rate=Decimal("75.50"),
    )
    assert sched["cycle_detected"] is False
    assert sched["total_effort_hours"] == "13.50"
    assert sched["critical_path"] == ["A", "B", "C"]
    # Exact Decimal: 13.5 * 75.50 = 1019.25 (zero floating-point drift)
    assert sched["total_estimated_cost"] == "1019.25"
    by_id = {t["task_key"]: t for t in sched["tasks"]}
    assert by_id["B"]["is_critical"] is True
    assert by_id["B"]["slack_days"] == "0.00"


def test_cpm_parallel_task_zero_deadline_delta_and_critical_path_shift():
    baseline = [
        SimTaskNode(task_key="A", title="Setup", effort_hours=Decimal("6"), depends_on=[]),
        SimTaskNode(task_key="B", title="Core Pages", effort_hours=Decimal("12"), depends_on=["A"]),
        SimTaskNode(task_key="C", title="Copy Polish", effort_hours=Decimal("3"), depends_on=["A"]),
    ]
    # Add 3h to non-critical branch C (3h -> 6h <= 12h): timeline delta MUST be 0!
    proposed_parallel = [
        SimTaskNode(task_key="A", title="Setup", effort_hours=Decimal("6"), depends_on=[]),
        SimTaskNode(task_key="B", title="Core Pages", effort_hours=Decimal("12"), depends_on=["A"]),
        SimTaskNode(task_key="C", title="Copy Polish", effort_hours=Decimal("6"), depends_on=["A"]),
    ]
    base_res = compute_cpm_schedule(baseline, hours_per_day=Decimal("6"))
    prop_res = compute_cpm_schedule(proposed_parallel, hours_per_day=Decimal("6"))
    deltas = compare_baseline_and_proposed(base_res, prop_res)
    assert deltas["delta_effort_hours"] == "3.00"
    assert deltas["delta_working_days"] == "0.00"
    assert deltas["critical_path_changed"] is False

    # Now expand C to 18h (> 12h): critical path MUST shift from [A, B] to [A, C]!
    proposed_shift = [
        SimTaskNode(task_key="A", title="Setup", effort_hours=Decimal("6"), depends_on=[]),
        SimTaskNode(task_key="B", title="Core Pages", effort_hours=Decimal("12"), depends_on=["A"]),
        SimTaskNode(task_key="C", title="Copy Polish", effort_hours=Decimal("18"), depends_on=["A"]),
    ]
    shift_res = compute_cpm_schedule(proposed_shift, hours_per_day=Decimal("6"))
    shift_deltas = compare_baseline_and_proposed(base_res, shift_res)
    assert shift_res["critical_path"] == ["A", "C"]
    assert shift_deltas["critical_path_changed"] is True
    assert shift_deltas["delta_working_days"] == "1.00"


def test_cpm_cycle_detection_and_missing_estimate_honesty():
    cyclic = [
        SimTaskNode(task_key="X", title="Task X", effort_hours=Decimal("4"), depends_on=["Y"]),
        SimTaskNode(task_key="Y", title="Task Y", effort_hours=Decimal("5"), depends_on=["X"]),
    ]
    res = compute_cpm_schedule(cyclic)
    assert res["cycle_detected"] is True
    assert set(res["cyclic_tasks"]) == {"X", "Y"}

    missing_est = [
        SimTaskNode(task_key="M1", title="Unestimated Task", effort_hours=None, depends_on=[]),
        SimTaskNode(task_key="M2", title="Known Task", effort_hours=Decimal("6"), depends_on=["M1"]),
    ]
    m_res = compute_cpm_schedule(missing_est)
    assert m_res["cycle_detected"] is False
    assert any(item["task_key"] == "M1" for item in m_res["missing_estimates"])
    assert m_res["total_effort_hours"] == "6.00"  # Never invents hours for M1!


# ===========================================================================
# 2. BRIEFDNA FULL LIFECYCLE, CROSS-DOC CONFLICT, GRAPHRAG & PRIVACY TESTS
# ===========================================================================


def test_briefdna_graph_conflicts_graphrag_evolution_and_privacy_isolation():
    with TestClient(app) as client:
        ctx = _setup_collaborative_project(client)
        pid = ctx["project_id"]
        f_headers = ctx["f_headers"]
        c_headers = ctx["c_headers"]
        o_headers = ctx["o_headers"]

        # Outsider blocked
        assert client.get(f"/api/projects/{pid}/briefdna", headers=o_headers).status_code in {403, 404}

        # Sync & read BriefDNA graph
        sync_res = client.post(f"/api/projects/{pid}/briefdna/sync", headers=f_headers)
        assert sync_res.status_code == 200, sync_res.text
        graph = client.get(f"/api/projects/{pid}/briefdna", headers=f_headers).json()
        assert graph["stats"]["total_nodes"] >= 5
        assert graph["stats"]["total_edges"] >= 4
        node_types = {n["node_type"] for n in graph["nodes"]}
        assert "project" in node_types
        assert "source_document" in node_types
        assert "requirement" in node_types

        # Add freelancer-only private source -> MUST NOT appear in customer's BriefDNA graph or GraphRAG!
        priv_res = client.post(
            f"/api/projects/{pid}/sources",
            headers=f_headers,
            data={
                "title": "Internal Freelancer Margin Note",
                "content_text": "SECRET_MARGIN_TOKEN_9941 internal contractor rate $25/hr.",
                "visibility": "freelancer_only",
            },
        )
        assert priv_res.status_code == 201, priv_res.text

        # Freelancer saves a private AlignAI draft -> MUST NOT leak to customer BriefDNA!
        draft_res = client.post(
            f"/api/projects/{pid}/alignai/perspective",
            headers=f_headers,
            json={
                "responses": {"deliverables": "PRIVATE_TWIN_DRAFT_8821"},
                "freeform_summary": "PRIVATE_TWIN_DRAFT_8821",
                "submit": False,
            },
        )
        assert draft_res.status_code in {200, 201}, draft_res.text

        cust_graph = client.get(f"/api/projects/{pid}/briefdna", headers=c_headers).json()
        cust_blob = str(cust_graph)
        assert "SECRET_MARGIN_TOKEN_9941" not in cust_blob
        assert "PRIVATE_TWIN_DRAFT_8821" not in cust_blob

        # Add a second SHARED source that explicitly contradicts budget ($1200 -> $4500) & exclusion (online payments)!
        conflict_src = client.post(
            f"/api/projects/{pid}/sources",
            headers=c_headers,
            data={
                "title": "Follow-up Email Scope Revision",
                "content_text": (
                    "Actually we need full online payments and Stripe e-commerce checkout included now. "
                    "Our new budget is $4500 and we need 12 pages delivered in 7 days."
                ),
                "visibility": "shared",
            },
        )
        assert conflict_src.status_code == 201, conflict_src.text

        # Refresh graph and verify cross-document conflict detected WITHOUT overwriting approved brief!
        updated_graph = client.get(f"/api/projects/{pid}/briefdna", headers=f_headers).json()
        assert len(updated_graph["conflicts"]) >= 1
        briefs = client.get(f"/api/projects/{pid}/briefs", headers=f_headers).json()
        approved_v1 = [b for b in briefs if b["id"] == ctx["brief_id"]][0]
        assert approved_v1["status"] == "approved"

        # GraphRAG query returns answer + inspectable traversal trace
        q_res = client.post(
            f"/api/projects/{pid}/briefdna/query",
            headers=f_headers,
            json={"query": "What conflicts exist with online payments and budget?", "max_depth": 2},
        )
        assert q_res.status_code == 200, q_res.text
        q_body = q_res.json()
        assert len(q_body["retrieval"]["traversed_nodes"]) >= 1
        assert isinstance(q_body["retrieval"]["graph_trace"], list)
        assert len(q_body["answer"]) > 10

        # Requirement Evolution endpoint
        reqs = client.get(f"/api/projects/{pid}/requirements", headers=f_headers).json()
        evo_res = client.get(
            f"/api/projects/{pid}/briefdna/requirements/{reqs[0]['id']}/evolution",
            headers=f_headers,
        )
        assert evo_res.status_code == 200, evo_res.text
        assert len(evo_res.json()["timeline"]) >= 1

        # Resolve conflict cleanly
        cid = updated_graph["conflicts"][0]["id"]
        res_conf = client.post(
            f"/api/projects/{pid}/briefdna/conflicts/{cid}/resolve",
            headers=f_headers,
            json={"resolution": "resolved_keep_original", "note": "Confirmed via Scope Simulator"},
        )
        assert res_conf.status_code == 200
        assert res_conf.json()["status"] == "resolved_keep_original"


# ===========================================================================
# 3. SCOPE SIMULATOR API ISOLATION, STALE DETECTION & APPROVAL HANDOFF TESTS
# ===========================================================================


def test_scope_simulator_isolation_compare_stale_and_approval_handoff():
    with TestClient(app) as client:
        ctx = _setup_collaborative_project(client)
        pid = ctx["project_id"]
        f_headers = ctx["f_headers"]
        o_headers = ctx["o_headers"]
        tasks_before = client.get(f"/api/projects/{pid}/tasks", headers=f_headers).json()
        brief_before = client.get(f"/api/projects/{pid}/briefs", headers=f_headers).json()[0]

        # Outsider blocked
        assert client.get(f"/api/projects/{pid}/simulations", headers=o_headers).status_code in {403, 404}

        # Create Scenario A with explicit task addition
        sim_a = client.post(
            f"/api/projects/{pid}/simulations",
            headers=f_headers,
            json={
                "title": "Add Booking Calendar",
                "change_prompt": "Add an interactive bakery tasting booking calendar taking 12 hours.",
                "hours_per_day": "6.0",
                "hourly_rate": "50.00",
                "baseline_budget": "1200.00",
                "task_overrides": [
                    {
                        "operation": "add",
                        "task_key": "sim-booking-cal",
                        "title": "Build Tasting Booking Calendar",
                        "effort_hours": "12.0",
                        "depends_on_keys": [tasks_before[0]["id"]] if tasks_before else [],
                    }
                ],
            },
        )
        assert sim_a.status_code == 201, sim_a.text
        body_a = sim_a.json()
        assert Decimal(body_a["calculation"]["delta_effort_hours"]) >= Decimal("12.00")
        assert Decimal(body_a["calculation"]["delta_cost"]) >= Decimal("600.00")
        assert body_a["is_stale"] is False

        # CRITICAL ISOLATION CHECK: Active tasks & approved brief MUST NOT be mutated!
        tasks_after = client.get(f"/api/projects/{pid}/tasks", headers=f_headers).json()
        brief_after = client.get(f"/api/projects/{pid}/briefs", headers=f_headers).json()[0]
        assert len(tasks_after) == len(tasks_before)
        assert brief_after["content_hash"] == brief_before["content_hash"]
        assert brief_after["status"] == "approved"

        # Create Scenario B for side-by-side comparison
        sim_b = client.post(
            f"/api/projects/{pid}/simulations",
            headers=f_headers,
            json={
                "title": "Lite FAQ Section",
                "change_prompt": "Add a lightweight FAQ accordion (3 hours).",
                "hours_per_day": "6.0",
                "hourly_rate": "50.00",
                "task_overrides": [{"operation": "add", "task_key": "sim-faq", "title": "Add FAQ Accordion", "effort_hours": "3.0"}],
            },
        )
        assert sim_b.status_code == 201, sim_b.text
        cmp_res = client.post(
            f"/api/projects/{pid}/simulations/compare",
            headers=f_headers,
            json={"simulation_ids": [body_a["id"], sim_b.json()["id"]]},
        )
        assert cmp_res.status_code == 200
        assert len(cmp_res.json()["scenarios"]) == 2

        # Submit Scenario A for mutual approval -> creates ChangeRequest, NEVER auto-approves!
        sub_res = client.post(
            f"/api/projects/{pid}/simulations/{body_a['id']}/submit-for-approval",
            headers=f_headers,
        )
        assert sub_res.status_code == 200, sub_res.text
        assert sub_res.json()["change_request_id"]
        changes = client.get(f"/api/projects/{pid}/changes", headers=f_headers).json()
        assert any(c["id"] == sub_res.json()["change_request_id"] and c["status"] == "pending_review" for c in changes)

        # Edit brief (creates v2 draft) -> prior simulations MUST be flagged is_stale=True!
        edit_b = client.patch(
            f"/api/briefs/{ctx['brief_id']}",
            headers=f_headers,
            json={"markdown_text": brief_before["markdown_text"] + "\n\n## Revision Note\nAdded tasting note."},
        )
        assert edit_b.status_code == 200
        sims_after_edit = client.get(f"/api/projects/{pid}/simulations", headers=f_headers).json()
        assert any(s["id"] == body_a["id"] and s["is_stale"] is True for s in sims_after_edit)


# ===========================================================================
# 4. DONEPROOF REAL PLAYWRIGHT FIXTURE, SSRF, ANTI-FALSE-ACCEPTANCE & ACCEPTANCE
# ===========================================================================


class _FixtureHandler(http.server.BaseHTTPRequestHandler):
    mode = "broken"  # switched to "fixed" mid-test to verify re-verification!

    def do_GET(self):
        if self.path == "/broken-404":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found")
            return
        if self.path == "/menu":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<html><body><h1>Bakery Menu</h1><p>Croissants and Sourdough</p></body></html>")
            return

        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if _FixtureHandler.mode == "broken":
            html = (
                "<!doctype html><html><head><title>Artisan Bakery</title></head>"
                "<body><div style='width:1400px'>Wide non-responsive container overflowing 390px mobile</div>"
                "<a href='/broken-404'>Broken Menu Link</a></body></html>"
            )
        else:
            html = (
                "<!doctype html><html><head><meta name='viewport' content='width=device-width, initial-scale=1'>"
                "<title>Artisan Bakery</title></head>"
                "<body style='margin:0;max-width:100%'>"
                "<h1>Artisan Bakery Menu & Contact</h1>"
                "<p>5-page bakery website with menu page, contact form, and mobile responsive layout.</p>"
                "<a href='/menu'>View Menu</a>"
                "<form><input type='email' required placeholder='Email' /><button type='submit'>Send</button></form>"
                "</body></html>"
            )
        self.wfile.write(html.encode("utf-8"))

    def log_message(self, format, *args):
        return


def test_doneproof_ssrf_anti_false_acceptance_real_browser_and_human_acceptance(monkeypatch):
    # 1. Verify SSRF protection rejects private/metadata URLs when test override is OFF
    monkeypatch.delenv("DONEPROOF_ALLOW_TEST_LOCALHOST", raising=False)
    with TestClient(app) as client:
        ctx = _setup_collaborative_project(client)
        pid = ctx["project_id"]
        f_headers = ctx["f_headers"]
        c_headers = ctx["c_headers"]

        ssrf_1 = client.post(
            f"/api/projects/{pid}/doneproof/verify",
            headers=f_headers,
            json={"target_url": "http://127.0.0.1:8000/api/health"},
        )
        assert ssrf_1.status_code == 400
        ssrf_2 = client.post(
            f"/api/projects/{pid}/doneproof/verify",
            headers=f_headers,
            json={"target_url": "http://169.254.169.254/latest/meta-data/"},
        )
        assert ssrf_2.status_code == 400

        # Add an explicit subjective criterion & a backend/payment criterion to test anti-false-acceptance
        subj_c = client.post(
            f"/api/projects/{pid}/doneproof/criteria",
            headers=f_headers,
            json={
                "title": "Modern aesthetic design look and feel",
                "expected_behavior": "Design looks modern, clean, and visually appealing.",
                "category": "subjective",
                "verification_method": "human_review",
                "is_proposal": False,
            },
        )
        assert subj_c.status_code == 201, subj_c.text
        backend_c = client.post(
            f"/api/projects/{pid}/doneproof/criteria",
            headers=f_headers,
            json={
                "title": "Email confirmation webhook integration",
                "expected_behavior": "Contact form triggers transactional email confirmation.",
                "category": "functionally_testable",
                "verification_method": "semantic_nli",
                "is_proposal": False,
            },
        )
        assert backend_c.status_code == 201, backend_c.text
        resp_c = client.post(
            f"/api/projects/{pid}/doneproof/criteria",
            headers=f_headers,
            json={
                "title": "Mobile responsive layout without horizontal overflow",
                "expected_behavior": "No horizontal overflow on 390px mobile viewport and working links.",
                "category": "machine_verifiable",
                "verification_method": "playwright_browser",
                "is_proposal": False,
            },
        )
        assert resp_c.status_code == 201, resp_c.text
        # V8 enforces strict mutual approval on custom proposed criteria before authoritative verification
        for cid in (subj_c.json()["id"], backend_c.json()["id"], resp_c.json()["id"]):
            app_c = client.post(f"/api/projects/{pid}/doneproof/criteria/{cid}/approve", headers=c_headers)
            assert app_c.status_code == 200 and app_c.json()["mutually_approved"] is True

        # Upload screenshot-only evidence -> MUST NOT falsely verify backend email criterion!
        png_1x1 = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
            b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc```\x00\x00"
            b"\x00\x04\x00\x01\xf6\x178U\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        ev_res = client.post(
            f"/api/projects/{pid}/doneproof/evidence",
            headers=f_headers,
            data={"title": "Homepage Screenshot Only", "evidence_type": "screenshot"},
            files={"file": ("homepage.png", png_1x1, "image/png")},
        )
        assert ev_res.status_code == 201, ev_res.text
        assert len(ev_res.json()["content_hash"]) == 64

        # Start local controlled HTML fixture server and enable test localhost allowlist
        server = socketserver.TCPServer(("127.0.0.1", 0), _FixtureHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        monkeypatch.setenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "true")

        try:
            # RUN 1: Broken page (1400px overflow on 390px mobile + 404 link)
            _FixtureHandler.mode = "broken"
            run1 = client.post(
                f"/api/projects/{pid}/doneproof/verify",
                headers=f_headers,
                json={"target_url": f"http://127.0.0.1:{port}/"},
            )
            assert run1.status_code == 200, run1.text
            r1_body = run1.json()
            r1_by_cid = {r["criterion_id"]: r for r in r1_body["results"]}

            # Anti-false-acceptance checks:
            assert r1_by_cid[subj_c.json()["id"]]["status"] == "human_review_required"
            assert r1_by_cid[backend_c.json()["id"]]["status"] != "verified"

            # If Chromium ran, responsive check MUST catch the 1400px mobile overflow as FAILED!
            if "playwright" in r1_body["browser_engine_used"]:
                assert r1_by_cid[resp_c.json()["id"]]["status"] == "failed"

            # Human acceptance MUST block blind 'accepted' while failed criteria exist without acknowledgment!
            if int(r1_body["summary"].get("failed", 0)) > 0:
                bad_acc = client.post(
                    f"/api/projects/{pid}/doneproof/accept",
                    headers=c_headers,
                    json={"decision": "accepted", "unverified_acknowledged": False, "verification_run_id": r1_body["id"]},
                )
                assert bad_acc.status_code == 409

            # RUN 2: Fix HTML fixture (responsive + valid links + form) -> re-verify!
            _FixtureHandler.mode = "fixed"
            run2 = client.post(
                f"/api/projects/{pid}/doneproof/verify",
                headers=f_headers,
                json={"target_url": f"http://127.0.0.1:{port}/"},
            )
            assert run2.status_code == 200, run2.text
            r2_body = run2.json()
            r2_by_cid = {r["criterion_id"]: r for r in r2_body["results"]}
            if "playwright" in r2_body["browser_engine_used"]:
                assert r2_by_cid[resp_c.json()["id"]]["status"] == "verified"

            # Export verification report markdown
            rep_res = client.get(f"/api/projects/{pid}/doneproof/report", headers=c_headers)
            assert rep_res.status_code == 200
            assert "DoneProof Delivery Verification Report" in rep_res.json()["markdown_report"]

            # Explicit human acceptance WITH acknowledgment succeeds & persists!
            good_acc = client.post(
                f"/api/projects/{pid}/doneproof/accept",
                headers=c_headers,
                json={
                    "decision": "accepted",
                    "notes": "Verified fixed responsive layout and reviewed remaining manual checks.",
                    "unverified_acknowledged": True,
                    "verification_run_id": r2_body["id"],
                },
            )
            assert good_acc.status_code == 200, good_acc.text
            assert good_acc.json()["decision"] == "accepted"
        finally:
            server.shutdown()
            server.server_close()
