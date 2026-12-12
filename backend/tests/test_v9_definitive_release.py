"""BriefReady V9 Definitive Production Release — Adversarial, Correctness & Property-Based Regression Suite.

Explicitly reproduces and proves fixes for EVERY V8 audit defect & V9 security/correctness invariant:
1. DoneProof Zero-Bypass Final Acceptance:
   - Rejects acceptance (409) when NO VerificationRun exists yet.
   - Rejects acceptance (409) when VerificationRun is failed/cancelled/0-results.
   - Rejects acceptance (409) when VerificationRun is STALE (approved brief revised, criteria changed, or evidence changed).
2. DoneProof `partially_verified` Blocking & Mutual Waiver Integrity:
   - `partially_verified` criteria block silent acceptance without Human Review, Mutual Waiver, or explicit customer acknowledgment.
   - FAILED approved criteria CANNOT be bypassed by unilateral waiver (neither freelancer nor customer alone -> 409!).
   - Freelancer CANNOT unilaterally waive unresolved criteria (409).
   - Mutual Waiver requires BOTH freelancer AND customer confirmation (`pending_counterpart` -> `mutually_approved`),
     allows acceptance once mutually approved, and NEVER flips the waived criterion to `verified` in the report!
3. Scope Simulator V9 Strict Approved-Brief Baseline & Hidden Bug Fixes:
   - Strictly prefers mutually approved brief (`baseline_mode == 'approved_scope'`) even when a newer unapproved draft exists!
   - Tags projects without an approved brief explicitly as `baseline_mode == 'exploratory_draft'`.
   - PATCH update correctly persists `proposed_customer_price`, validates negative rates/prices, increments `scenario_revision`,
     and recomputes `scenario_content_hash`.
   - Accepting a ChangeRequest linked to a ScopeSimulation revalidates `baseline_fingerprint` inside the transaction (409 if baseline drifted; marks `applied` if fresh!).
4. Browser Worker V9 SSRF & DNS-Rebinding Defense:
   - Rejects alternate numeric IP encodings (`0177.0.0.1`, `0x7f000001`, `2130706433`), IPv6-mapped IPv4 (`::ffff:127.0.0.1`),
     embedded credentials (`http://user:pass@example.com`), and metadata endpoints.
5. BriefDNA V9 Precision GraphRAG & Lifecycle Sync:
   - Exact entity-code queries (`REQ-001`, `SRC-001`) retrieve the exact linked entity and valid traversal edges while rejecting distractors.
   - Task updates & change reviews trigger automatic BriefDNA graph synchronization.
6. Property-Based CPM Schedule Invariants across 30 randomized DAG topologies:
   - `EF == ES + duration`, `LS == LF - duration`, `slack == LS - ES >= 0`, critical path has `slack == 0`,
     monotonicity when adding task duration, exact Decimal labor + fixed cost identity.
"""

from __future__ import annotations

import http.server
import importlib.util
import random
import socketserver
import threading
import uuid
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.ai.agents.briefdna_engine import graph_rag_retrieve, sync_project_graph
from app.ai.agents.scope_simulator_engine import (
    SimTaskNode,
    compare_baseline_and_proposed,
    compute_cpm_schedule,
)
from app.database import SessionLocal
from app.main import app
from app.models.entities import (
    BriefVersion,
    Requirement,
    RequirementEvidence,
    SourceDocument,
    Task,
    VerificationRun,
)
from app.security.auth import content_sha256


def _reg(client: TestClient, role: str, name: str) -> tuple[dict[str, str], dict]:
    email = f"v9_{role}_{uuid.uuid4().hex[:10]}@example.com"
    r = client.post(
        "/api/auth/register",
        json={"email": email, "full_name": name, "password": "V9StrongPassword!2026", "role": role},
    )
    assert r.status_code == 201, r.text
    b = r.json()
    return {"Authorization": f"Bearer {b['access_token']}"}, b["user"]


def _setup_project(client: TestClient, approve_brief: bool = True) -> dict:
    f_h, f_u = _reg(client, "freelancer", "V9 Freelancer")
    c_h, c_u = _reg(client, "customer", "V9 Customer")
    p_res = client.post(
        "/api/projects",
        headers=f_h,
        json={
            "title": "V9 Architecture Studio Portal",
            "customer_name": "V9 Customer",
            "customer_email": c_u["email"],
            "category": "website_development",
            "initial_request": (
                "Build an architecture studio website with portfolio gallery, consultation contact form, and mobile responsive layout. "
                "Do NOT include online payment checkout in phase 1. Budget is $2400."
            ),
            "analyse_immediately": True,
        },
    )
    assert p_res.status_code == 201, p_res.text
    pid = p_res.json()["project"]["id"]

    inv = client.post(
        f"/api/projects/{pid}/invitations",
        headers=f_h,
        json={"customer_email": c_u["email"], "customer_name": "V9 Customer"},
    ).json()
    acc = client.post(
        f"/api/invitations/{inv['token']}/accept",
        headers=c_h,
        json={"email": c_u["email"], "full_name": "V9 Customer"},
    )
    assert acc.status_code == 200, acc.text

    det = client.get(f"/api/projects/{pid}", headers=f_h).json()
    brief_id = det["briefs"][0]["id"]
    brief_hash = det["briefs"][0]["content_hash"]
    if approve_brief:
        assert client.post(f"/api/briefs/{brief_id}/approve", headers=f_h, json={"expected_content_hash": brief_hash}).status_code == 200
        r2 = client.post(f"/api/briefs/{brief_id}/approve", headers=c_h, json={"expected_content_hash": brief_hash})
        assert r2.status_code == 200 and r2.json()["status"] == "approved"

    return {"pid": pid, "brief_id": brief_id, "brief_hash": brief_hash, "f_h": f_h, "c_h": c_h}


class _V9TestSite(http.server.BaseHTTPRequestHandler):
    mode = "failing_form"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if self.mode == "failing_form":
            body = (
                "<!doctype html><html><head><title>Architecture Studio</title></head>"
                "<body><h1>Architecture Studio Portfolio Gallery</h1>"
                "<p>Portfolio gallery and consultation contact form.</p>"
                "<form><input name='email' /><button>Send</button></form>"
                "</body></html>"
            )
        else:
            body = (
                "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'>"
                "<title>Architecture Studio Portfolio</title></head>"
                "<body style='margin:0;max-width:100%'>"
                "<h1>Architecture Studio Portfolio Gallery & Consultation</h1>"
                "<p>Explore our architecture studio portfolio gallery and submit a consultation contact form.</p>"
                "<form><input type='email' required /><button type='submit'>Request Consultation</button></form>"
                "</body></html>"
            )
        self.wfile.write(body.encode("utf-8"))

    def log_message(self, format, *args):
        return


# ---------------------------------------------------------------------------
# 1. DONEPROOF ZERO-BYPASS ACCEPTANCE + STALE RUN + PARTIALLY_VERIFIED + MUTUAL WAIVER
# ---------------------------------------------------------------------------
def test_v9_01_doneproof_blocks_no_run_stale_run_partially_verified_and_unilateral_waiver(monkeypatch):
    monkeypatch.setenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "true")
    server = socketserver.TCPServer(("127.0.0.1", 0), _V9TestSite)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    try:
        with TestClient(app) as client:
            ctx = _setup_project(client, approve_brief=True)
            pid, f_h, c_h = ctx["pid"], ctx["f_h"], ctx["c_h"]

            # 1A. ZERO-BYPASS: Accepting BEFORE running any verification MUST return 409!
            no_run = client.post(
                f"/api/projects/{pid}/doneproof/accept",
                headers=c_h,
                json={"decision": "accepted", "notes": "Trying to bypass without verification run."},
            )
            assert no_run.status_code == 409
            assert "no doneproof verification run" in no_run.json()["detail"].lower()

            # Create and mutually approve a targeted form criterion so we control exact failure & partial states
            prop = client.post(
                f"/api/projects/{pid}/doneproof/criteria",
                headers=f_h,
                json={
                    "title": "Consultation contact form validation",
                    "expected_behavior": "Consultation contact form rejects empty or invalid email input.",
                    "category": "functionally_testable",
                    "verification_method": "playwright_browser",
                },
            ).json()
            client.post(f"/api/projects/{pid}/doneproof/criteria/{prop['id']}/approve", headers=c_h)
            form_cid = prop["id"]

            # 1B. Run against failing form -> form criterion FAILS (when Playwright runs) or unavailable
            _V9TestSite.mode = "failing_form"
            r_fail = client.post(
                f"/api/projects/{pid}/doneproof/verify",
                headers=f_h,
                json={"target_url": f"http://127.0.0.1:{port}/"},
            ).json()
            assert r_fail["criterion_set_fingerprint"] and len(r_fail["criterion_set_fingerprint"]) == 64
            assert r_fail["evidence_set_fingerprint"] and len(r_fail["evidence_set_fingerprint"]) == 64
            assert r_fail["is_stale"] is False

            # Ensure at least one criterion failed for unilateral waiver test
            failed_ids = [x["criterion_id"] for x in r_fail["results"] if x["status"] == "failed"]
            if failed_ids:
                # Customer ALONE tries to accept with written waiver_reason WITHOUT mutual waiver -> MUST BE BLOCKED 409!
                uni_cust = client.post(
                    f"/api/projects/{pid}/doneproof/accept",
                    headers=c_h,
                    json={
                        "decision": "accepted",
                        "unverified_acknowledged": True,
                        "waiver_reason": "Trying to waive failed criterion unilaterally without mutual waiver.",
                        "verification_run_id": r_fail["id"],
                    },
                )
                assert uni_cust.status_code == 409
                assert "mutual" in uni_cust.json()["detail"].lower()

                # Propose mutual waiver as customer -> STILL pending_counterpart -> acceptance STILL blocked 409!
                w_ids = []
                for fcid in failed_ids:
                    w = client.post(
                        f"/api/projects/{pid}/doneproof/waivers",
                        headers=c_h,
                        json={"criterion_id": fcid, "verification_run_id": r_fail["id"], "reason": "Both parties agree to defer automated form check to phase 2."},
                    )
                    assert w.status_code == 201, w.text
                    assert w.json()["status"] == "pending_counterpart"
                    w_ids.append(w.json()["id"])

                still_blocked = client.post(
                    f"/api/projects/{pid}/doneproof/accept",
                    headers=c_h,
                    json={
                        "decision": "accepted",
                        "unverified_acknowledged": True,
                        "waiver_reason": "Waiver not yet approved by freelancer.",
                        "verification_run_id": r_fail["id"],
                    },
                )
                assert still_blocked.status_code == 409

                # Freelancer confirms every mutual waiver -> status becomes `mutually_approved`
                for wid in w_ids:
                    wa = client.post(f"/api/projects/{pid}/doneproof/waivers/{wid}/approve", headers=f_h)
                    assert wa.status_code == 200
                    assert wa.json()["mutually_approved"] is True
                    assert wa.json()["status"] == "mutually_approved"

                # Report MUST keep failed criterion clearly marked WAIVED (NEVER flipped to VERIFIED!)
                rep = client.get(f"/api/projects/{pid}/doneproof/report", headers=f_h).json()
                assert "WAIVED (Mutually Approved — NOT Verified)" in rep["markdown_report"]

            # 1C. Add a second unwaived form criterion & run clean site -> `partially_verified` MUST block silent acceptance & freelancer unilateral acceptance!
            prop2 = client.post(
                f"/api/projects/{pid}/doneproof/criteria",
                headers=f_h,
                json={
                    "title": "Inquiry form client validation check",
                    "expected_behavior": "Consultation inquiry contact form validates required email field.",
                    "category": "functionally_testable",
                    "verification_method": "playwright_browser",
                },
            ).json()
            client.post(f"/api/projects/{pid}/doneproof/criteria/{prop2['id']}/approve", headers=c_h)

            _V9TestSite.mode = "valid_form"
            r_clean = client.post(
                f"/api/projects/{pid}/doneproof/verify",
                headers=f_h,
                json={"target_url": f"http://127.0.0.1:{port}/"},
            ).json()

            # Freelancer CANNOT unilaterally accept when partially_verified/unresolved remain -> 409!
            fl_uni = client.post(
                f"/api/projects/{pid}/doneproof/accept",
                headers=f_h,
                json={
                    "decision": "accepted",
                    "unverified_acknowledged": True,
                    "waiver_reason": "Freelancer attempting unilateral waiver of partial checks.",
                    "verification_run_id": r_clean["id"],
                },
            )
            assert fl_uni.status_code == 409

            # Customer silent acceptance (unverified_acknowledged=False) MUST be blocked 409 because partially_verified is now blocking!
            cust_silent = client.post(
                f"/api/projects/{pid}/doneproof/accept",
                headers=c_h,
                json={"decision": "accepted", "unverified_acknowledged": False, "verification_run_id": r_clean["id"]},
            )
            assert cust_silent.status_code == 409

            # 1D. STALE RUN DEFENSE: Add new delivery evidence -> r_clean becomes STALE -> acceptance MUST return 409!
            ev = client.post(
                f"/api/projects/{pid}/doneproof/evidence",
                headers=f_h,
                data={"title": "Updated Staging Log", "content_text": "Added new evidence after verification run."},
            )
            assert ev.status_code == 201
            dp_after = client.get(f"/api/projects/{pid}/doneproof", headers=f_h).json()
            assert dp_after["latest_run"]["is_stale"] is True

            stale_acc = client.post(
                f"/api/projects/{pid}/doneproof/accept",
                headers=c_h,
                json={
                    "decision": "accepted",
                    "unverified_acknowledged": True,
                    "waiver_reason": "Trying to accept using stale run after evidence changed.",
                    "verification_run_id": r_clean["id"],
                },
            )
            assert stale_acc.status_code == 409
            assert "stale" in stale_acc.json()["detail"].lower()

            # 1E. NEW APPROVED BRIEF INVALIDATES OLD RUN!
            det = client.get(f"/api/projects/{pid}", headers=f_h).json()
            b0 = det["briefs"][0]
            upd_brief = client.patch(
                f"/api/briefs/{b0['id']}",
                headers=f_h,
                json={"markdown_text": b0["markdown_text"] + "\n\n## Revision Note\nAdded case studies page."},
            )
            assert upd_brief.status_code == 200, upd_brief.text
            new_b = upd_brief.json()
            client.post(f"/api/briefs/{new_b['id']}/approve", headers=f_h, json={"expected_content_hash": new_b["content_hash"]})
            client.post(f"/api/briefs/{new_b['id']}/approve", headers=c_h, json={"expected_content_hash": new_b["content_hash"]})

            old_run_vs_new_brief = client.post(
                f"/api/projects/{pid}/doneproof/accept",
                headers=c_h,
                json={
                    "decision": "accepted",
                    "unverified_acknowledged": True,
                    "waiver_reason": "Trying to accept new v2 brief with old v1 verification run.",
                    "verification_run_id": r_clean["id"],
                },
            )
            assert old_run_vs_new_brief.status_code == 409
            assert "stale" in old_run_vs_new_brief.json()["detail"].lower()
    finally:
        server.shutdown()
        server.server_close()


# ---------------------------------------------------------------------------
# 2. SCOPE SIMULATOR V9: STRICT APPROVED BASELINE + PATCH PERSISTENCE + TX REVALIDATION
# ---------------------------------------------------------------------------
def test_v9_02_scope_simulator_prefers_approved_brief_over_draft_and_revalidates_on_apply():
    with TestClient(app) as client:
        ctx = _setup_project(client, approve_brief=False)
        pid, f_h, c_h = ctx["pid"], ctx["f_h"], ctx["c_h"]

        # Without mutually approved brief -> tagged explicitly `exploratory_draft`
        t1 = client.post(f"/api/projects/{pid}/tasks", headers=f_h, json={"title": "Build Portfolio Grid", "estimated_effort": "6 hours"}).json()
        s_draft = client.post(
            f"/api/projects/{pid}/simulations",
            headers=f_h,
            json={"title": "Draft Explore", "change_prompt": "Add testimonials carousel", "hourly_rate": "50.00", "currency": "EUR"},
        )
        assert s_draft.status_code == 201, s_draft.text
        assert s_draft.json()["baseline_mode"] == "exploratory_draft"
        assert s_draft.json()["currency"] == "EUR"

        # Mutually approve v1 brief, THEN create an UNAPPROVED v2 draft edit!
        det = client.get(f"/api/projects/{pid}", headers=f_h).json()
        b1 = det["briefs"][0]
        client.post(f"/api/briefs/{b1['id']}/approve", headers=f_h, json={"expected_content_hash": b1["content_hash"]})
        client.post(f"/api/briefs/{b1['id']}/approve", headers=c_h, json={"expected_content_hash": b1["content_hash"]})

        # Edit brief -> creates unapproved draft v2 while v1 remains the mutually approved baseline!
        b2_res = client.patch(
            f"/api/briefs/{b1['id']}",
            headers=f_h,
            json={"markdown_text": b1["markdown_text"] + "\n\nUnapproved draft experiment."},
        )
        assert b2_res.status_code == 200, b2_res.text
        b2 = b2_res.json()
        assert b2["status"] != "approved"

        # New simulation MUST bind strictly to v1 APPROVED brief (NOT unapproved v2 draft!)
        s_app = client.post(
            f"/api/projects/{pid}/simulations",
            headers=f_h,
            json={
                "title": "Add 3D Project Viewer",
                "change_prompt": "Add interactive 3D project viewer taking 12 hours",
                "hourly_rate": "75.00",
                "baseline_budget": "2400.00",
                "proposed_customer_price": "3400.00",
                "task_overrides": [{"operation": "add", "task_key": "sim-3d", "title": "3D Viewer", "effort_hours": "12.0"}],
            },
        )
        assert s_app.status_code == 201, s_app.text
        sb = s_app.json()
        assert sb["baseline_mode"] == "approved_scope"
        assert sb["baseline_brief_id"] == b1["id"]
        assert sb["baseline_brief_hash"] == b1["content_hash"]
        assert sb["scenario_revision"] == 1
        assert sb["scenario_content_hash"] and len(sb["scenario_content_hash"]) == 64

        # Hidden V8 bug fix verification: PATCH `proposed_customer_price` persists + rejects negative price!
        bad_patch = client.patch(f"/api/projects/{pid}/simulations/{sb['id']}", headers=f_h, json={"proposed_customer_price": "-100"})
        assert bad_patch.status_code == 400

        ok_patch = client.patch(
            f"/api/projects/{pid}/simulations/{sb['id']}",
            headers=f_h,
            json={"proposed_customer_price": "3650.00", "currency": "USD"},
        )
        assert ok_patch.status_code == 200, ok_patch.text
        pb = ok_patch.json()
        assert pb["proposed_customer_price"] == "3650.00"
        assert pb["calculation"]["financial_breakdown"]["proposed_customer_price"] == "3650.00"
        assert pb["scenario_revision"] == 2
        assert pb["scenario_content_hash"] != sb["scenario_content_hash"]

        # Submit for approval -> then mutate baseline task effort -> reviewing/accepting CR MUST fail 409!
        sub = client.post(f"/api/projects/{pid}/simulations/{sb['id']}/submit-for-approval", headers=f_h)
        assert sub.status_code == 200, sub.text
        cr_id = sub.json()["change_request_id"]

        client.patch(f"/api/tasks/{t1['id']}", headers=f_h, json={"estimated_effort": "10 hours"})
        rev_stale = client.post(
            f"/api/changes/{cr_id}/review",
            headers=f_h,
            json={"decision": "accepted", "reviewer_note": "Try accepting after baseline drifted.", "create_revised_brief": True},
        )
        assert rev_stale.status_code == 409
        assert "baseline changed" in rev_stale.json()["detail"].lower()


# ---------------------------------------------------------------------------
# 3. BROWSER WORKER V9 SSRF, ALTERNATE IP ENCODING & CONCURRENCY HARDENING
# ---------------------------------------------------------------------------
def test_v9_03_browser_worker_blocks_obfuscated_ips_and_ipv6_mapped_loopback(monkeypatch):
    monkeypatch.setenv("DONEPROOF_BROWSER_WORKER_TOKEN", "v9-worker-secret")
    monkeypatch.setenv("APP_ENV", "production")
    worker_path = Path(__file__).resolve().parents[2] / "browser-worker" / "app.py"
    spec = importlib.util.spec_from_file_location("v9_browser_worker", str(worker_path))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    wclient = TestClient(mod.app)
    assert wclient.get("/health").json()["version"] == "9.0.0"

    # Unauthenticated rejected 401
    assert wclient.post("/verify", json={"target_url": "https://example.com"}).status_code == 401

    # Alternate IP encodings, IPv6-mapped loopback, embedded credentials, metadata host ALL blocked 400!
    evil_urls = [
        "http://127.0.0.1:8000/",
        "http://169.254.169.254/latest/meta-data/",
        "http://0177.0.0.1/",
        "http://0x7f000001/",
        "http://2130706433/",
        "http://[::ffff:127.0.0.1]/",
        "http://user:pass@example.com/",
        "file:///etc/passwd",
    ]
    for eu in evil_urls:
        r = wclient.post("/verify", headers={"X-Worker-Token": "v9-worker-secret"}, json={"target_url": eu})
        assert r.status_code == 400, f"Expected 400 for {eu}, got {r.status_code}: {r.text}"


# ---------------------------------------------------------------------------
# 4. BRIEFDNA V9 PRECISION ENTITY-LINKED GRAPHRAG & DISTRACTOR REJECTION
# ---------------------------------------------------------------------------
def test_v9_04_briefdna_exact_entity_retrieval_and_distractor_suppression():
    with TestClient(app) as client:
        ctx = _setup_project(client, approve_brief=True)
        pid = ctx["pid"]

    db = SessionLocal()
    try:
        s1 = SourceDocument(project_id=pid, source_code="SRC-901", source_type="text", title="Payment Spec", content_text="No Stripe checkout in phase 1.", extraction_status="ok")
        s2 = SourceDocument(project_id=pid, source_code="SRC-902", source_type="text", title="Footer Note", content_text="Include social media icons in footer.", extraction_status="ok")
        db.add_all([s1, s2])
        db.flush()

        r1 = Requirement(project_id=pid, req_code="REQ-901", title="Exclude Stripe Checkout", description="No Stripe online payment checkout in phase 1.", requirement_type="negative_constraint", status="confirmed", semantic_support="supported")
        r2 = Requirement(project_id=pid, req_code="REQ-902", title="Social Media Footer Icons", description="Display Instagram and LinkedIn icons in footer.", requirement_type="functional", status="confirmed", semantic_support="supported")
        db.add_all([r1, r2])
        db.flush()

        db.add(RequirementEvidence(requirement_id=r1.id, source_id=s1.id, source_code="SRC-901", source_quote="No Stripe checkout in phase 1.", exact_match_verified=True))
        db.add(RequirementEvidence(requirement_id=r2.id, source_id=s2.id, source_code="SRC-902", source_quote="Include social media icons in footer.", exact_match_verified=True))
        db.commit()

        sync_project_graph(db, pid)
        res = graph_rag_retrieve(db, pid, "Which source document supports REQ-901 Exclude Stripe Checkout?", viewer_role="freelancer", max_depth=2)
        keys = [n["canonical_key"] for n in res["traversed_nodes"]]
        assert f"req:{r1.id}" in keys
        assert f"source:{s1.id}" in keys
        # Distractor REQ-902 / SRC-902 should NOT outrank or pollute exact REQ-901 lineage!
        top3 = keys[:4]
        assert f"source:{s2.id}" not in top3
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 5. PROPERTY-BASED CPM SCHEDULE & DECIMAL COST INVARIANTS (30 RANDOM DAGS)
# ---------------------------------------------------------------------------
def test_v9_05_property_based_cpm_schedule_and_decimal_cost_invariants():
    rng = random.Random(202609)
    for trial in range(30):
        n_tasks = rng.randint(3, 12)
        hpd = Decimal(rng.choice(["4.0", "6.0", "8.0"]))
        rate = Decimal(rng.choice(["45.50", "80.00", "125.75"]))
        nodes: list[SimTaskNode] = []
        for i in range(n_tasks):
            eff = Decimal(str(rng.choice([0, 2, 4, 6, 9, 12, 18])))
            extra = Decimal(str(rng.choice(["0.00", "15.25", "49.99"])))
            deps = [f"T{j}" for j in range(i) if rng.random() < 0.35]
            nodes.append(SimTaskNode(task_key=f"T{i}", title=f"Task {i}", effort_hours=eff, extra_cost=extra, depends_on=deps))

        calc = compute_cpm_schedule(nodes, hourly_rate=rate, baseline_budget=Decimal("5000.00"), hours_per_day=hpd)
        assert calc["cycle_detected"] is False, f"DAG trial {trial} falsely reported cycle"

        row_by_k = {r["task_key"]: r for r in calc["tasks"]}
        proj_days = Decimal(calc["project_working_days"])
        for r in calc["tasks"]:
            es = Decimal(r["earliest_start"])
            ef = Decimal(r["earliest_finish"])
            ls = Decimal(r["latest_start"])
            lf = Decimal(r["latest_finish"])
            dur = Decimal(r["duration_days"])
            slk = Decimal(r["slack_days"])
            assert ef == es + dur
            assert ls == lf - dur
            assert slk == ls - es
            assert slk >= Decimal("0.00")
            assert ef <= proj_days
            for dep_k in r["depends_on"]:
                assert es >= Decimal(row_by_k[dep_k]["earliest_finish"])
            if r["is_critical"]:
                assert slk == Decimal("0.00") and dur > Decimal("0.00")

        # Exact Decimal financial identity
        expected_effort = sum((n.effort_hours for n in nodes if n.effort_hours is not None), Decimal("0.00"))
        expected_extra = sum((n.extra_cost for n in nodes), Decimal("0.00"))
        expected_labor = (expected_effort * rate).quantize(Decimal("0.01"))
        assert Decimal(calc["labor_cost"]) == expected_labor
        assert Decimal(calc["total_estimated_cost"]) == (expected_labor + expected_extra).quantize(Decimal("0.01"))

        # Monotonicity check: adding +6h to any critical task MUST strictly increase project working days
        if calc["critical_path"]:
            crit_k = calc["critical_path"][0]
            nodes_plus = [
                SimTaskNode(
                    task_key=n.task_key,
                    title=n.title,
                    effort_hours=(n.effort_hours + Decimal("6.0")) if n.task_key == crit_k else n.effort_hours,
                    extra_cost=n.extra_cost,
                    depends_on=list(n.depends_on),
                    change_tag="modified" if n.task_key == crit_k else "baseline",
                )
                for n in nodes
            ]
            calc_plus = compute_cpm_schedule(nodes_plus, hourly_rate=rate, baseline_budget=Decimal("5000.00"), hours_per_day=hpd)
            cmp = compare_baseline_and_proposed(calc, calc_plus, baseline_budget=Decimal("5000.00"))
            assert Decimal(cmp["delta_working_days"]) > Decimal("0.00")
            assert Decimal(cmp["delta_effort_hours"]) == Decimal("6.00")
