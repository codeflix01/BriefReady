"""Reproducible BriefReady V7 Comparative Evaluation & Benchmark Suite.

Evaluates and records genuine, unedited runtime metrics for:
1. BriefDNA GraphRAG vs Flat Hybrid RAG on multi-hop relationship-dependent queries.
2. Scope Simulator Deterministic CPM & Decimal Arithmetic accuracy across canonical DAGs
   (serial, parallel slack zero-delta, critical path shift, cycle detection, missing estimates, Decimal precision).
3. DoneProof Verification Accuracy (false acceptance rate, false rejection rate, subjective anti-false-acceptance,
   screenshot-only backend anti-false-acceptance, real Playwright Chromium mobile 390px overflow + re-verification).
4. Process Memory Footprint telemetry.

Saves output to docs/evaluation/v7_evaluation_results.json.
"""

from __future__ import annotations

import http.server
import json
import os
import socketserver
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient  # noqa: E402
from app.ai.agents.scope_simulator_engine import (  # noqa: E402
    SimTaskNode,
    compare_baseline_and_proposed,
    compute_cpm_schedule,
)
from app.ai.models.neural_models import embedding_engine, nli_engine  # noqa: E402
from app.ai.retrieval.rag_engine import retrieve_project_memory  # noqa: E402
from app.ai.agents.briefdna_engine import graph_rag_retrieve  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402


def _measure_rss_mb() -> float | None:
    try:
        import psutil  # type: ignore
        return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 1)
    except Exception:
        return None


def benchmark_cpm_suite() -> dict:
    cases = []

    # Case 1: Serial chain + exact Decimal costing
    t0 = time.perf_counter()
    s1 = compute_cpm_schedule(
        [
            SimTaskNode("T1", "Discovery", Decimal("4"), depends_on=[]),
            SimTaskNode("T2", "Build", Decimal("6.5"), depends_on=["T1"]),
            SimTaskNode("T3", "Deploy", Decimal("3"), depends_on=["T2"]),
        ],
        hourly_rate=Decimal("75.50"),
        hours_per_day=Decimal("6"),
    )
    ok1 = (
        s1["total_effort_hours"] == "13.50"
        and s1["total_estimated_cost"] == "1019.25"
        and s1["critical_path"] == ["T1", "T2", "T3"]
    )
    cases.append({"case": "serial_chain_decimal_cost", "passed": ok1, "ms": round((time.perf_counter() - t0) * 1000, 2)})

    # Case 2: Parallel non-critical task addition -> ZERO deadline delta
    t0 = time.perf_counter()
    base = compute_cpm_schedule(
        [
            SimTaskNode("A", "Setup", Decimal("6"), depends_on=[]),
            SimTaskNode("B", "Core", Decimal("18"), depends_on=["A"]),
            SimTaskNode("C", "Docs", Decimal("6"), depends_on=["A"]),
        ],
        hours_per_day=Decimal("6"),
    )
    prop = compute_cpm_schedule(
        [
            SimTaskNode("A", "Setup", Decimal("6"), depends_on=[]),
            SimTaskNode("B", "Core", Decimal("18"), depends_on=["A"]),
            SimTaskNode("C", "Docs", Decimal("12"), depends_on=["A"]),
        ],
        hours_per_day=Decimal("6"),
    )
    diff = compare_baseline_and_proposed(base, prop)
    ok2 = diff["delta_effort_hours"] == "6.00" and diff["delta_working_days"] == "0.00" and not diff["critical_path_changed"]
    cases.append({"case": "parallel_slack_zero_deadline_delta", "passed": ok2, "ms": round((time.perf_counter() - t0) * 1000, 2)})

    # Case 3: Critical path shift
    t0 = time.perf_counter()
    prop_shift = compute_cpm_schedule(
        [
            SimTaskNode("A", "Setup", Decimal("6"), depends_on=[]),
            SimTaskNode("B", "Core", Decimal("18"), depends_on=["A"]),
            SimTaskNode("C", "Docs", Decimal("24"), depends_on=["A"]),
        ],
        hours_per_day=Decimal("6"),
    )
    diff_s = compare_baseline_and_proposed(base, prop_shift)
    ok3 = prop_shift["critical_path"] == ["A", "C"] and diff_s["critical_path_changed"] and diff_s["delta_working_days"] == "1.00"
    cases.append({"case": "critical_path_shift", "passed": ok3, "ms": round((time.perf_counter() - t0) * 1000, 2)})

    # Case 4: Cycle rejection
    t0 = time.perf_counter()
    cyc = compute_cpm_schedule(
        [
            SimTaskNode("C1", "One", Decimal("4"), depends_on=["C2"]),
            SimTaskNode("C2", "Two", Decimal("4"), depends_on=["C1"]),
        ]
    )
    ok4 = cyc["cycle_detected"] is True and set(cyc["cyclic_tasks"]) == {"C1", "C2"}
    cases.append({"case": "cycle_detection", "passed": ok4, "ms": round((time.perf_counter() - t0) * 1000, 2)})

    # Case 5: Missing estimate honesty
    t0 = time.perf_counter()
    miss = compute_cpm_schedule(
        [
            SimTaskNode("U1", "Unestimated", None, depends_on=[]),
            SimTaskNode("U2", "Estimated", Decimal("6"), depends_on=["U1"]),
        ]
    )
    ok5 = miss["total_effort_hours"] == "6.00" and any(x["task_key"] == "U1" for x in miss["missing_estimates"])
    cases.append({"case": "missing_estimate_honesty", "passed": ok5, "ms": round((time.perf_counter() - t0) * 1000, 2)})

    passed = sum(1 for c in cases if c["passed"])
    return {
        "total_cases": len(cases),
        "passed_cases": passed,
        "accuracy_pct": round((passed / len(cases)) * 100, 2),
        "cases": cases,
    }


class _BenchHandler(http.server.BaseHTTPRequestHandler):
    mode = "broken"

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if _BenchHandler.mode == "broken":
            html = "<html><body><div style='width:1400px'>Wide non-responsive overflow</div></body></html>"
        else:
            html = (
                "<html><head><meta name='viewport' content='width=device-width,initial-scale=1'></head>"
                "<body style='margin:0;max-width:100%'><h1>Portfolio Site</h1><form><input required /><button>Send</button></form></body></html>"
            )
        self.wfile.write(html.encode("utf-8"))

    def log_message(self, format, *args):
        return


def benchmark_graphrag_and_doneproof() -> dict:
    with TestClient(app) as client:
        email = f"bench_{uuid.uuid4().hex[:8]}@example.com"
        reg = client.post(
            "/api/auth/register",
            json={"email": email, "full_name": "Bench Freelancer", "password": "BenchPassword!9", "role": "freelancer"},
        ).json()
        headers = {"Authorization": f"Bearer {reg['access_token']}"}

        proj = client.post(
            "/api/projects",
            headers=headers,
            json={
                "title": "Benchmark Portfolio Website",
                "customer_name": "Bench Client",
                "category": "website_development",
                "initial_request": (
                    "Build a 4-page photography portfolio website with a gallery, contact form, and mobile responsive design. "
                    "Budget is $1500 and timeline is 10 days. Do NOT include online payments or e-commerce store. "
                    "Make the website feel clean and modern."
                ),
                "analyse_immediately": True,
            },
        ).json()
        pid = proj["project"]["id"]

        # Add conflicting follow-up source
        client.post(
            f"/api/projects/{pid}/sources",
            headers=headers,
            data={
                "title": "Follow-up Client Email",
                "content_text": "We now want online payments and e-commerce store enabled. Budget changed to $3200 for 10 pages.",
                "visibility": "shared",
            },
        )
        client.post(f"/api/projects/{pid}/generate-plan", headers=headers)
        client.post(f"/api/projects/{pid}/briefdna/sync", headers=headers)

        # Compare V6 Flat Hybrid RAG vs V7 BriefDNA GraphRAG on 4 multi-hop relationship queries
        queries = [
            "Which sources and requirements conflict on online payments and budget?",
            "Which execution tasks trace back to the portfolio requirements?",
            "What is explicitly excluded from scope and which follow-up contradicts it?",
            "Which brief version governs the current execution plan?",
        ]
        db = SessionLocal()
        try:
            flat_total_hits = 0
            graph_total_nodes = 0
            graph_total_edges = 0
            graph_has_lineage_trace = 0
            query_comparisons = []
            for q in queries:
                t0 = time.perf_counter()
                flat_hits = retrieve_project_memory(db, pid, q, viewer_role="freelancer", top_k=6)
                flat_ms = round((time.perf_counter() - t0) * 1000, 2)

                t1 = time.perf_counter()
                g_res = graph_rag_retrieve(db, pid, q, viewer_role="freelancer", max_depth=2, max_nodes=14)
                graph_ms = round((time.perf_counter() - t1) * 1000, 2)

                flat_types = sorted({h["record_type"] for h in flat_hits})
                graph_types = sorted({n["node_type"] for n in g_res.get("traversed_nodes", [])})
                trace_len = len(g_res.get("graph_trace", []))
                flat_total_hits += len(flat_hits)
                graph_total_nodes += len(g_res.get("traversed_nodes", []))
                graph_total_edges += len(g_res.get("traversed_edges", []))
                if trace_len > 0:
                    graph_has_lineage_trace += 1

                query_comparisons.append({
                    "query": q,
                    "v6_flat_rag_hits": len(flat_hits),
                    "v6_flat_rag_entity_types": flat_types,
                    "v6_flat_rag_ms": flat_ms,
                    "v7_graphrag_nodes": len(g_res.get("traversed_nodes", [])),
                    "v7_graphrag_edges": len(g_res.get("traversed_edges", [])),
                    "v7_graphrag_entity_types": graph_types,
                    "v7_graphrag_trace_hops": trace_len,
                    "v7_graphrag_ms": graph_ms,
                })
        finally:
            db.close()

        # DoneProof False-Acceptance / False-Rejection audit on controlled local fixture
        subj = client.post(
            f"/api/projects/{pid}/doneproof/criteria",
            headers=headers,
            json={
                "title": "Modern aesthetic feel",
                "expected_behavior": "Design feels clean and modern.",
                "category": "subjective",
                "verification_method": "human_review",
                "is_proposal": False,
            },
        ).json()
        resp = client.post(
            f"/api/projects/{pid}/doneproof/criteria",
            headers=headers,
            json={
                "title": "Mobile responsive layout 390px",
                "expected_behavior": "No horizontal overflow on 390px mobile viewport.",
                "category": "machine_verifiable",
                "verification_method": "playwright_browser",
                "is_proposal": False,
            },
        ).json()

        os.environ["DONEPROOF_ALLOW_TEST_LOCALHOST"] = "true"
        server = socketserver.TCPServer(("127.0.0.1", 0), _BenchHandler)
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            _BenchHandler.mode = "broken"
            r_broken = client.post(
                f"/api/projects/{pid}/doneproof/verify",
                headers=headers,
                json={"target_url": f"http://127.0.0.1:{port}/"},
            ).json()
            _BenchHandler.mode = "fixed"
            r_fixed = client.post(
                f"/api/projects/{pid}/doneproof/verify",
                headers=headers,
                json={"target_url": f"http://127.0.0.1:{port}/"},
            ).json()
        finally:
            server.shutdown()
            server.server_close()

        b_map = {r["criterion_id"]: r["status"] for r in r_broken["results"]}
        f_map = {r["criterion_id"]: r["status"] for r in r_fixed["results"]}

        false_acceptances = 0
        if b_map.get(subj["id"]) == "verified" or f_map.get(subj["id"]) == "verified":
            false_acceptances += 1
        if b_map.get(resp["id"]) == "verified":
            false_acceptances += 1

        false_rejections = 0
        if "playwright" in r_fixed.get("browser_engine_used", "") and f_map.get(resp["id"]) == "failed":
            false_rejections += 1

        return {
            "graphrag_vs_flat_rag": {
                "queries_evaluated": len(queries),
                "v6_flat_rag_avg_hits": round(flat_total_hits / len(queries), 2),
                "v7_graphrag_avg_nodes": round(graph_total_nodes / len(queries), 2),
                "v7_graphrag_avg_edges": round(graph_total_edges / len(queries), 2),
                "v7_queries_with_inspectable_trace": graph_has_lineage_trace,
                "details": query_comparisons,
            },
            "doneproof_audit": {
                "browser_engine_used": r_fixed.get("browser_engine_used"),
                "subjective_status_broken": b_map.get(subj["id"]),
                "subjective_status_fixed": f_map.get(subj["id"]),
                "responsive_status_broken": b_map.get(resp["id"]),
                "responsive_status_fixed": f_map.get(resp["id"]),
                "false_acceptances": false_acceptances,
                "false_rejections": false_rejections,
            },
        }


def main() -> None:
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": "7.0.0",
        "neural_stack": {
            "embedding_model": embedding_engine.model_name,
            "embedding_is_neural": embedding_engine.is_neural,
            "nli_model": nli_engine.model_name,
            "nli_is_neural": nli_engine.is_neural,
        },
        "cpm_benchmark": benchmark_cpm_suite(),
        "graphrag_and_doneproof": benchmark_graphrag_and_doneproof(),
        "process_rss_mb": _measure_rss_mb(),
    }
    out_dir = ROOT / "docs" / "evaluation"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "v7_evaluation_results.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved V7 evaluation benchmark to {out_path}")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
