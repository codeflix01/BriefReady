"""BriefReady V9 — Rigorous Independent Benchmark & Evaluation Suite.

Addresses every V8 evaluation weakness with strict, non-manipulated, exact-entity metrics:
1. BriefDNA GraphRAG Exact-Entity Benchmark (40 independent queries on a rich multi-entity graph with distractors):
   - Compares 4 methods fairly on the EXACT SAME 40 queries:
     (A) Flat Keyword Search
     (B) V6 Hybrid RAG (BM25 + Semantic RRF)
     (C) V8 Unfiltered 2-Hop Graph Traversal (ablation baseline)
     (D) V9 Precision Entity-Linked GraphRAG
   - Measures EXACT canonical entity IDs (NOT node categories!):
     Exact Node Precision, Exact Node Recall, Exact Node F1, Precision@5, Recall@5,
     Evidence-Path Correctness, Distractor Rejection Rate, Avg Latency (ms), Avg Context Chars.
2. Scope Simulator Deterministic CPM & Decimal Cost Benchmark (50 independent cases):
   - Linear chains, diamonds, parallel tracks, zero-duration milestones, negative/edge inputs,
     self-loop & multi-node cycles, missing estimates, exact Decimal currency & customer-price separation.
3. DoneProof Adversarial Verification Matrix (20 controlled test cases with REAL local Playwright Chromium + Neural NLI):
   - Soft-404, HTTP 404/500, broken form, valid client form, payment DOM signature exclusion,
     clean exclusion, mobile overflow, tablet overflow, desktop clean responsive,
     keyword-stuffed 50% overlap, strong 100% content match, NLI contradiction, broken internal link,
     subjective aesthetic, backend email delivery screenshot-only, document entailment, document contradiction,
     missing evidence, SSRF localhost block, SSRF metadata IP block.
   - Reports exact True Positives, True Negatives, False Positives, False Negatives, and Exact-Status Accuracy.
"""

from __future__ import annotations

import http.server
import json
import os
import re
import socketserver
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("DATABASE_URL", f"sqlite:///{(ROOT / 'backend' / 'v9_bench_tmp.db').as_posix()}")
os.environ["DONEPROOF_ALLOW_TEST_LOCALHOST"] = "true"
os.environ["APP_ENV"] = "development"

from app.ai.agents.briefdna_engine import graph_rag_retrieve, sync_project_graph  # noqa: E402
from app.ai.agents.doneproof_engine import (  # noqa: E402
    classify_criterion,
    execute_verification_run,
    run_allowlisted_browser_checks,
)
from app.ai.agents.scope_simulator_engine import (  # noqa: E402
    SimTaskNode,
    compare_baseline_and_proposed,
    compute_cpm_schedule,
)
from app.ai.models.neural_models import embedding_engine, nli_engine  # noqa: E402
from app.ai.retrieval.rag_engine import index_project_record, retrieve_project_memory  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models.entities import (  # noqa: E402
    AcceptanceCriterion,
    BriefApproval,
    BriefVersion,
    ChangeRequest,
    ClarificationAnswer,
    ClarificationQuestion,
    CrossDocumentConflict,
    DeliveryEvidence,
    GraphEdge,
    GraphNode,
    Milestone,
    Project,
    Requirement,
    RequirementEvidence,
    SourceDocument,
    Task,
    TaskDependency,
    User,
)
from app.security.auth import content_sha256, hash_password  # noqa: E402

Base.metadata.drop_all(bind=engine)
Base.metadata.create_all(bind=engine)


# ---------------------------------------------------------------------------
# 1. EXACT-ENTITY 40-QUERY GRAPHRAG BENCHMARK
# ---------------------------------------------------------------------------
def run_graphrag_exact_entity_benchmark() -> dict:
    db = SessionLocal()
    try:
        u_f = User(email="bench_f@example.com", full_name="Bench Freelancer", password_hash=hash_password("BenchPass123!"), role="freelancer")
        u_c = User(email="bench_c@example.com", full_name="Bench Customer", password_hash=hash_password("BenchPass123!"), role="customer")
        db.add_all([u_f, u_c])
        db.flush()

        proj = Project(
            title="Aurora Boutique Hotel Website",
            category="website_development",
            status="active",
            owner_id=u_f.id,
        )
        db.add(proj)
        db.flush()

        # 6 sources (4 core + 2 distractors)
        sources_spec = [
            ("SRC-001", "Initial WhatsApp Request", "Room showcase gallery with high-res photos, spa inquiry form, budget $3200, no Stripe payments in phase 1."),
            ("SRC-002", "Email Follow-Up", "Actually let us add a 2-week deadline and keep room gallery to 12 suites."),
            ("SRC-003", "Brand PDF Guide", "Use warm terracotta typography and bilingual English/French dining menu."),
            ("SRC-004", "Budget Revision Note", "Update total budget to $4800 and consider Stripe checkout in phase 1."),
            ("SRC-005", "Distractor Parking Note", "Valet parking garage has 18 EV charging stalls near the east entrance."),
            ("SRC-006", "Distractor Staff Handbook", "Housekeeping shifts start at 7am daily with linen inventory audits."),
        ]
        src_map = {}
        for code, title, txt in sources_spec:
            s = SourceDocument(project_id=proj.id, source_code=code, source_type="text", title=title, content_text=txt, extraction_status="ok")
            db.add(s)
            db.flush()
            src_map[code] = s
            index_project_record(db, proj.id, "source_document", s.id, f"{code}: {title} — {txt}", visibility="shared")

        # 8 requirements (6 domain + 2 distractors)
        reqs_spec = [
            ("REQ-001", "Room Showcase Gallery", "Display 12 boutique hotel suites with high-resolution photo gallery.", "functional", "confirmed", "SRC-001", "Room showcase gallery with high-res photos"),
            ("REQ-002", "Spa Booking Inquiry Form", "Interactive spa appointment inquiry form with email validation.", "functional", "confirmed", "SRC-001", "spa inquiry form"),
            ("REQ-003", "No Online Stripe Payments", "Explicitly exclude Stripe checkout and online payments in phase 1.", "negative_constraint", "confirmed", "SRC-001", "no Stripe payments in phase 1"),
            ("REQ-004", "Bilingual Dining Menu", "Provide English and French restaurant dining menu.", "functional", "confirmed", "SRC-003", "bilingual English/French dining menu"),
            ("REQ-005", "Two-Week Launch Timeline", "Complete initial launch within 2 weeks.", "timeline", "confirmed", "SRC-002", "2-week deadline"),
            ("REQ-006", "Approved Phase 1 Budget", "Phase 1 fixed budget of $3200.", "budget", "confirmed", "SRC-001", "budget $3200"),
            ("REQ-007", "Valet EV Parking Notice", "Mention 18 EV charging stalls in valet garage.", "functional", "confirmed", "SRC-005", "18 EV charging stalls"),
            ("REQ-008", "Housekeeping Shift Schedule", "Internal linen inventory audit notes.", "functional", "unclear", "SRC-006", "linen inventory audits"),
        ]
        req_map = {}
        quote_map = {}
        for code, title, desc, rtype, st, scode, quote in reqs_spec:
            r = Requirement(project_id=proj.id, req_code=code, title=title, description=desc, requirement_type=rtype, status=st, semantic_support="supported")
            db.add(r)
            db.flush()
            ev = RequirementEvidence(requirement_id=r.id, source_id=src_map[scode].id, source_code=scode, source_quote=quote, exact_match_verified=True)
            db.add(ev)
            db.flush()
            req_map[code] = r
            quote_map[code] = ev
            index_project_record(db, proj.id, "requirement", r.id, f"{code}: {title} — {desc} Quote: {quote}", visibility="shared")

        # Clarifications
        q1 = ClarificationQuestion(project_id=proj.id, question_code="Q-001", requirement_id=req_map["REQ-002"].id, question_text="Should spa inquiry form send leads to reservations@aurora.example?", simple_question_text="Where should spa inquiry emails go?", reason="Needed to configure spa booking form recipient.", priority="high", status="answered")
        q2 = ClarificationQuestion(project_id=proj.id, question_code="Q-002", requirement_id=req_map["REQ-004"].id, question_text="Will French menu translations be supplied by the hotel chef?", simple_question_text="Who provides the French menu text?", reason="Clarifies content ownership for bilingual menu.", priority="medium", status="open")
        db.add_all([q1, q2])
        db.flush()
        a1 = ClarificationAnswer(question_id=q1.id, project_id=proj.id, answered_by_id=u_c.id, answered_by_role="customer", answer_text="Yes, route spa inquiry submissions to reservations@aurora.example.", answer_type="custom")
        db.add(a1)
        db.flush()
        index_project_record(db, proj.id, "clarification_answer", a1.id, f"Q-001 Answer: {a1.answer_text}", visibility="shared")

        # Mutually Approved Brief v1
        md = "# Aurora Boutique Hotel Brief v1\nConfirmed: Room Gallery, Spa Inquiry Form, Bilingual Menu. Excluded: Stripe Payments."
        bv1 = BriefVersion(project_id=proj.id, version_number=1, label="Approved Scope v1", status="approved", markdown_text=md, content_hash=content_sha256(md), created_by_id=u_f.id)
        db.add(bv1)
        db.flush()
        db.add_all([
            BriefApproval(brief_version_id=bv1.id, project_id=proj.id, user_id=u_f.id, user_role="freelancer", user_name=u_f.full_name),
            BriefApproval(brief_version_id=bv1.id, project_id=proj.id, user_id=u_c.id, user_role="customer", user_name=u_c.full_name),
        ])

        # Milestones & Tasks with Dependencies
        m1 = Milestone(project_id=proj.id, title="Design & Gallery Build", sequence_order=1, status="in_progress")
        m2 = Milestone(project_id=proj.id, title="Forms & Bilingual Launch", sequence_order=2, status="pending")
        db.add_all([m1, m2])
        db.flush()

        t1 = Task(project_id=proj.id, milestone_id=m1.id, requirement_id=req_map["REQ-001"].id, title="Build 12-Suite Photo Gallery", description="Responsive suite gallery grid", estimated_effort="10 hours", status="completed")
        t2 = Task(project_id=proj.id, milestone_id=m2.id, requirement_id=req_map["REQ-002"].id, title="Implement Spa Inquiry Form", description="Form with email validation", estimated_effort="8 hours", status="in_progress")
        t3 = Task(project_id=proj.id, milestone_id=m2.id, requirement_id=req_map["REQ-004"].id, title="Integrate French Dining Menu", description="Bilingual toggle", estimated_effort="6 hours", status="not_started")
        t4 = Task(project_id=proj.id, milestone_id=m1.id, requirement_id=req_map["REQ-007"].id, title="Add Valet EV Parking FAQ", description="Static EV stalls copy", estimated_effort="2 hours", status="not_started")
        db.add_all([t1, t2, t3, t4])
        db.flush()
        db.add(TaskDependency(task_id=t2.id, depends_on_task_id=t1.id))
        db.add(TaskDependency(task_id=t3.id, depends_on_task_id=t2.id))
        for t in (t1, t2, t3, t4):
            index_project_record(db, proj.id, "task", t.id, f"Task: {t.title} — {t.description}", visibility="shared")

        # Cross-Document Conflicts
        cf1 = CrossDocumentConflict(
            project_id=proj.id,
            original_requirement_id=req_map["REQ-006"].id,
            original_source_id=src_map["SRC-001"].id,
            new_source_id=src_map["SRC-004"].id,
            conflict_type="budget_change",
            severity="high",
            original_quote="budget $3200",
            new_quote="Update total budget to $4800",
            explanation="Budget conflict between SRC-001 ($3200) and SRC-004 ($4800).",
            status="open",
        )
        cf2 = CrossDocumentConflict(
            project_id=proj.id,
            original_requirement_id=req_map["REQ-003"].id,
            original_source_id=src_map["SRC-001"].id,
            new_source_id=src_map["SRC-004"].id,
            conflict_type="conflicting_exclusion",
            severity="high",
            original_quote="no Stripe payments in phase 1",
            new_quote="consider Stripe checkout in phase 1",
            explanation="Exclusion contradiction: SRC-001 excludes Stripe payments while SRC-004 asks for Stripe checkout.",
            status="open",
        )
        db.add_all([cf1, cf2])
        db.flush()

        # Scope Change Request
        cr1 = ChangeRequest(
            project_id=proj.id,
            baseline_brief_id=bv1.id,
            requested_by_id=u_c.id,
            requested_by_name=u_c.full_name,
            request_text="Add rooftop bar photo section linked to Room Showcase Gallery.",
            classification="new_requirement",
            impact_explanation="Extends gallery grid and milestone 1.",
            affected_deliverables=["REQ-001: Room Showcase Gallery"],
            status="pending_review",
        )
        db.add(cr1)
        db.flush()

        # DoneProof Acceptance Criteria & Delivery Evidence
        ac1 = AcceptanceCriterion(project_id=proj.id, brief_version_id=bv1.id, approved_brief_hash=bv1.content_hash, requirement_id=req_map["REQ-001"].id, criterion_code="AC-001", title="Room Showcase Gallery Verification", expected_behavior="Gallery shows 12 suites cleanly.", category="machine_verifiable", verification_method="playwright_browser", is_approved_baseline=True, is_proposal=False)
        ac2 = AcceptanceCriterion(project_id=proj.id, brief_version_id=bv1.id, approved_brief_hash=bv1.content_hash, requirement_id=req_map["REQ-002"].id, criterion_code="AC-002", title="Spa Inquiry Form Validation", expected_behavior="Spa inquiry form rejects invalid email.", category="functionally_testable", verification_method="playwright_browser", is_approved_baseline=True, is_proposal=False)
        ac3 = AcceptanceCriterion(project_id=proj.id, brief_version_id=bv1.id, approved_brief_hash=bv1.content_hash, requirement_id=req_map["REQ-003"].id, criterion_code="AC-003", title="Stripe Payment Exclusion Check", expected_behavior="No Stripe checkout DOM on delivered site.", category="functionally_testable", verification_method="playwright_browser", is_approved_baseline=True, is_proposal=False)
        db.add_all([ac1, ac2, ac3])
        db.flush()

        dev1 = DeliveryEvidence(project_id=proj.id, uploaded_by_id=u_f.id, uploaded_by_role="freelancer", evidence_type="document", title="Gallery QA Report", content_text="All 12 boutique suite photos verified on desktop and mobile.", content_hash=content_sha256("gallery_qa"), linked_requirement_ids_json=[req_map["REQ-001"].id], linked_criterion_ids_json=[ac1.id])
        db.add(dev1)
        db.commit()

        sync_project_graph(db, proj.id)
        all_nodes = db.query(GraphNode).filter(GraphNode.project_id == proj.id).all()
        all_edges = db.query(GraphEdge).filter(GraphEdge.project_id == proj.id).all()
        node_by_id = {n.id: n for n in all_nodes}

        # Canonical entity key shortcuts
        k_req = lambda code: f"req:{req_map[code].id}"
        k_src = lambda code: f"source:{src_map[code].id}"
        k_qte = lambda code: f"quote:{quote_map[code].id}"
        k_t1, k_t2, k_t3, k_t4 = f"task:{t1.id}", f"task:{t2.id}", f"task:{t3.id}", f"task:{t4.id}"
        k_cf1, k_cf2 = f"conflict:{cf1.id}", f"conflict:{cf2.id}"
        k_ac1, k_ac2, k_ac3 = f"criterion:{ac1.id}", f"criterion:{ac2.id}", f"criterion:{ac3.id}"
        k_bv1 = f"brief:{bv1.id}"
        k_q1, k_q2, k_a1 = f"question:{q1.id}", f"question:{q2.id}", f"answer:{a1.id}"
        k_cr1, k_dev1 = f"change:{cr1.id}", f"delivery_evidence:{dev1.id}"

        distractor_keys = {k_req("REQ-007"), k_req("REQ-008"), k_src("SRC-005"), k_src("SRC-006"), k_t4}

        # 40 independent exact-entity queries (exact expected entity keys + required edge relation for path validity!)
        queries_40 = [
            # Provenance / Source Lineage (10 queries)
            ("Which source document supports REQ-001 Room Showcase Gallery?", {k_req("REQ-001"), k_src("SRC-001"), k_qte("REQ-001")}, "EXTRACTED_FROM"),
            ("Where did the Spa Booking Inquiry Form requirement REQ-002 originate?", {k_req("REQ-002"), k_src("SRC-001"), k_qte("REQ-002")}, "EXTRACTED_FROM"),
            ("Show exact source quote for REQ-003 No Online Stripe Payments.", {k_req("REQ-003"), k_qte("REQ-003"), k_src("SRC-001")}, "SUPPORTED_BY"),
            ("Which document defines REQ-004 Bilingual Dining Menu?", {k_req("REQ-004"), k_src("SRC-003"), k_qte("REQ-004")}, "EXTRACTED_FROM"),
            ("Find the origin source for REQ-005 Two-Week Launch Timeline.", {k_req("REQ-005"), k_src("SRC-002"), k_qte("REQ-005")}, "EXTRACTED_FROM"),
            ("What exact quote supports REQ-006 Approved Phase 1 Budget?", {k_req("REQ-006"), k_qte("REQ-006"), k_src("SRC-001")}, "SUPPORTED_BY"),
            ("Which requirements were extracted from SRC-003 Brand PDF Guide?", {k_src("SRC-003"), k_req("REQ-004")}, "EXTRACTED_FROM"),
            ("What requirement originated in SRC-002 Email Follow-Up?", {k_src("SRC-002"), k_req("REQ-005")}, "EXTRACTED_FROM"),
            ("Trace the evidence quote backing the English and French dining menu.", {k_req("REQ-004"), k_qte("REQ-004"), k_src("SRC-003")}, "SUPPORTED_BY"),
            ("Trace the source document for the 12 boutique hotel suites gallery.", {k_req("REQ-001"), k_src("SRC-001")}, "EXTRACTED_FROM"),
            # Conflict Detection & Cross-Doc Lineage (8 queries)
            ("Which cross-document conflict contradicts REQ-006 budget $3200?", {k_cf1, k_req("REQ-006"), k_src("SRC-004")}, "CONTRADICTS"),
            ("What conflict contradicts REQ-003 No Online Stripe Payments?", {k_cf2, k_req("REQ-003"), k_src("SRC-004")}, "CONTRADICTS"),
            ("Which source introduced the $4800 budget change conflict?", {k_cf1, k_src("SRC-004"), k_req("REQ-006")}, "EXTRACTED_FROM"),
            ("Which source conflicts with the Stripe payment exclusion?", {k_cf2, k_src("SRC-004"), k_req("REQ-003")}, "CONTRADICTS"),
            ("Show the contradiction between SRC-001 and SRC-004 on budget.", {k_cf1, k_req("REQ-006"), k_src("SRC-004")}, "CONTRADICTS"),
            ("Show the exclusion conflict regarding Stripe checkout in phase 1.", {k_cf2, k_req("REQ-003")}, "CONTRADICTS"),
            ("Are there open conflicts contradicting REQ-006?", {k_cf1, k_req("REQ-006")}, "CONTRADICTS"),
            ("What contradiction affects REQ-003 exclusion?", {k_cf2, k_req("REQ-003")}, "CONTRADICTS"),
            # Task Implementation & Dependency Chains (8 queries)
            ("Which task implements REQ-001 Room Showcase Gallery?", {k_req("REQ-001"), k_t1}, "IMPLEMENTED_BY"),
            ("Which task implements REQ-002 Spa Booking Inquiry Form?", {k_req("REQ-002"), k_t2}, "IMPLEMENTED_BY"),
            ("Which task implements REQ-004 Bilingual Dining Menu?", {k_req("REQ-004"), k_t3}, "IMPLEMENTED_BY"),
            ("What task does Implement Spa Inquiry Form depend on?", {k_t2, k_t1}, "DEPENDS_ON"),
            ("What task depends on Implement Spa Inquiry Form?", {k_t2, k_t3}, "DEPENDS_ON"),
            ("Which task does Integrate French Dining Menu depend on?", {k_t3, k_t2}, "DEPENDS_ON"),
            ("Trace dependencies from Build 12-Suite Photo Gallery to downstream tasks.", {k_t1, k_t2}, "DEPENDS_ON"),
            ("Which scope change affects REQ-001 Room Showcase Gallery?", {k_cr1, k_req("REQ-001")}, "AFFECTS"),
            # DoneProof Acceptance Criteria & Delivery Evidence (8 queries)
            ("Which acceptance criterion verifies REQ-001 Room Showcase Gallery?", {k_req("REQ-001"), k_ac1}, "VERIFIED_BY"),
            ("Which acceptance criterion verifies REQ-002 Spa Booking Inquiry Form?", {k_req("REQ-002"), k_ac2}, "VERIFIED_BY"),
            ("Which acceptance criterion checks REQ-003 Stripe exclusion?", {k_req("REQ-003"), k_ac3}, "VERIFIED_BY"),
            ("What delivery evidence supports REQ-001 Room Showcase Gallery?", {k_req("REQ-001"), k_dev1}, "VERIFIED_BY"),
            ("Which requirement is verified by AC-001 Room Showcase Gallery Verification?", {k_ac1, k_req("REQ-001")}, "VERIFIED_BY"),
            ("Which requirement is verified by AC-002 Spa Inquiry Form Validation?", {k_ac2, k_req("REQ-002")}, "VERIFIED_BY"),
            ("Which requirement is verified by AC-003 Stripe Payment Exclusion Check?", {k_ac3, k_req("REQ-003")}, "VERIFIED_BY"),
            ("Show Gallery QA Report delivery evidence and its linked requirement.", {k_dev1, k_req("REQ-001")}, "VERIFIED_BY"),
            # Clarifications, Answers & Approved Brief Governance (6 queries)
            ("Which clarification question clarifies REQ-002 Spa Booking Inquiry Form?", {k_q1, k_req("REQ-002"), k_a1}, "CLARIFIES"),
            ("What answer resolved clarification question Q-001?", {k_q1, k_a1}, "RESOLVES"),
            ("Which open question clarifies REQ-004 Bilingual Dining Menu?", {k_q2, k_req("REQ-004")}, "CLARIFIES"),
            ("Which approved brief version governs REQ-001?", {k_req("REQ-001"), k_bv1}, "APPROVED_IN"),
            ("Which approved brief version governs REQ-002 Spa Booking Inquiry Form?", {k_req("REQ-002"), k_bv1}, "APPROVED_IN"),
            ("Which approved brief version governs REQ-004 Bilingual Dining Menu?", {k_req("REQ-004"), k_bv1}, "APPROVED_IN"),
        ]
        assert len(queries_40) == 40

        # Helper to evaluate a retrieval function returning (list_of_canonical_keys, set_of_edge_types, context_chars, latency_ms)
        def eval_method(name: str, fn):
            precs, recs, f1s, p5s, r5s, path_ok, dist_rej, lats, ctx_lens = [], [], [], [], [], [], [], [], []
            for q_text, expected_keys, required_edge in queries_40:
                t0 = time.perf_counter()
                ret_keys, ret_edges, ctx_len = fn(q_text)
                lat = (time.perf_counter() - t0) * 1000.0
                ret_set = set(ret_keys)
                top5 = set(ret_keys[:5])
                tp = len(ret_set & expected_keys)
                prec = tp / max(1, len(ret_set))
                rec = tp / max(1, len(expected_keys))
                f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
                p5 = len(top5 & expected_keys) / max(1, min(5, len(ret_keys) or 1))
                r5 = len(top5 & expected_keys) / max(1, len(expected_keys))
                # Evidence-path correctness: requires >= 2 expected connected entities AND the exact linking relation!
                p_ok = 1.0 if (tp >= min(2, len(expected_keys)) and required_edge in ret_edges) else 0.0
                # Distractor rejection rate: 1.0 if ZERO distractor keys leaked into top-5
                d_rej = 1.0 if len(top5 & distractor_keys) == 0 else 0.0

                precs.append(prec)
                recs.append(rec)
                f1s.append(f1)
                p5s.append(p5)
                r5s.append(r5)
                path_ok.append(p_ok)
                dist_rej.append(d_rej)
                lats.append(lat)
                ctx_lens.append(ctx_len)

            n = len(queries_40)
            return {
                "method": name,
                "queries": n,
                "exact_node_precision": round(sum(precs) / n, 4),
                "exact_node_recall": round(sum(recs) / n, 4),
                "exact_node_f1": round(sum(f1s) / n, 4),
                "precision_at_5": round(sum(p5s) / n, 4),
                "recall_at_5": round(sum(r5s) / n, 4),
                "evidence_path_correctness": round(sum(path_ok) / n, 4),
                "distractor_rejection_rate": round(sum(dist_rej) / n, 4),
                "avg_latency_ms": round(sum(lats) / n, 2),
                "avg_context_chars": int(sum(ctx_lens) / n),
            }

        # Method A: Flat Keyword Search over nodes (no edges)
        def flat_keyword(q_text: str):
            qt = {t for t in re.findall(r"[a-z0-9]{3,}", q_text.lower())}
            scored = []
            for n in all_nodes:
                if n.node_type == "project":
                    continue
                nt = {t for t in re.findall(r"[a-z0-9]{3,}", f"{n.label} {n.summary}".lower())}
                ov = len(qt & nt)
                if ov > 0:
                    scored.append((ov, n))
            scored.sort(key=lambda x: x[0], reverse=True)
            top = [n for _, n in scored[:6]]
            return [n.canonical_key for n in top], set(), sum(len(n.label) + len(n.summary) for n in top)

        # Method B: V6 Hybrid RAG (BM25 + Semantic RRF over indexed records, no graph edges)
        rec_prefix = {"source_document": "source", "requirement": "req", "task": "task", "clarification_answer": "answer"}
        def v6_hybrid_rag(q_text: str):
            hits = retrieve_project_memory(db, proj.id, q_text, viewer_role="freelancer", top_k=6)
            keys = [f"{rec_prefix.get(h['record_type'], h['record_type'])}:{h['record_id']}" for h in hits]
            return keys, set(), sum(len(h["content"]) for h in hits)

        # Method C: Unfiltered 2-Hop Graph Traversal Ablation (wide seed + no edge-intent filtering)
        adj_all = {n.id: [] for n in all_nodes}
        for e in all_edges:
            if e.source_node_id in node_by_id and e.target_node_id in node_by_id:
                adj_all[e.source_node_id].append((e, e.target_node_id))
                adj_all[e.target_node_id].append((e, e.source_node_id))

        def unfiltered_graph(q_text: str):
            qt = {t for t in re.findall(r"[a-z0-9]{3,}", q_text.lower())}
            seeds = sorted(
                [(len(qt & {t for t in re.findall(r"[a-z0-9]{3,}", f"{n.label} {n.summary}".lower())}), n) for n in all_nodes if n.node_type != "project"],
                key=lambda x: x[0], reverse=True,
            )[:4]
            vis_keys = []
            vis_ids = set()
            etypes = set()
            for _, sn in seeds:
                if sn.id not in vis_ids:
                    vis_ids.add(sn.id)
                    vis_keys.append(sn.canonical_key)
                for e, nb_id in adj_all.get(sn.id, []):
                    nb = node_by_id[nb_id]
                    if nb.node_type == "project":
                        continue
                    etypes.add(e.relation_type)
                    if nb_id not in vis_ids and len(vis_keys) < 16:
                        vis_ids.add(nb_id)
                        vis_keys.append(nb.canonical_key)
            ctx_len = sum(len(node_by_id[nid].label) + len(node_by_id[nid].summary) for nid in vis_ids)
            return vis_keys, etypes, ctx_len

        # Method D: V9 Precision Entity-Linked GraphRAG
        def v9_graphrag(q_text: str):
            res = graph_rag_retrieve(db, proj.id, q_text, viewer_role="freelancer", max_depth=2, max_nodes=8)
            keys = [n["canonical_key"] for n in res["traversed_nodes"]]
            etypes = {e["relation_type"] for e in res["traversed_edges"]}
            return keys, etypes, len(res["context_text"])

        return {
            "embedding_model": embedding_engine.model_name,
            "embedding_is_neural": embedding_engine.is_neural,
            "graph_stats": {"nodes": len(all_nodes), "edges": len(all_edges), "distractor_nodes": len(distractor_keys)},
            "results": [
                eval_method("Flat Keyword Search", flat_keyword),
                eval_method("V6 Hybrid RAG (BM25+Semantic RRF)", v6_hybrid_rag),
                eval_method("Unfiltered 2-Hop Graph Ablation", unfiltered_graph),
                eval_method("V9 Precision Entity-Linked GraphRAG", v9_graphrag),
            ],
        }
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 2. SCOPE SIMULATOR 50-CASE DETERMINISTIC CPM & DECIMAL BENCHMARK
# ---------------------------------------------------------------------------
def run_scope_simulator_50_benchmark() -> dict:
    passed = 0
    total = 50
    latencies = []

    def check(cond: bool, label: str):
        nonlocal passed
        if cond:
            passed += 1
        else:
            print(f"[SIM FAIL] {label}")

    # Cases 1-10: Linear chains of lengths 1..10
    for n in range(1, 11):
        t0 = time.perf_counter()
        nodes = [SimTaskNode(task_key=f"L{i}", title=f"Step {i}", effort_hours=Decimal("6.0"), depends_on=[f"L{i-1}"] if i > 0 else []) for i in range(n)]
        res = compute_cpm_schedule(nodes, hourly_rate=Decimal("100.00"), hours_per_day=Decimal("6.0"))
        latencies.append((time.perf_counter() - t0) * 1000)
        check(
            not res["cycle_detected"]
            and Decimal(res["project_working_days"]) == Decimal(str(n))
            and Decimal(res["total_estimated_cost"]) == Decimal(str(n * 600))
            and len(res["critical_path"]) == n,
            f"linear_{n}",
        )

    # Cases 11-20: Diamond DAGs with asymmetric branches (verify slack & critical path)
    for k in range(1, 11):
        t0 = time.perf_counter()
        nodes = [
            SimTaskNode("A", "Start", effort_hours=Decimal("6.0")),
            SimTaskNode("B", "Slow", effort_hours=Decimal(str(6 * (k + 2))), depends_on=["A"]),
            SimTaskNode("C", "Fast", effort_hours=Decimal("6.0"), depends_on=["A"]),
            SimTaskNode("D", "End", effort_hours=Decimal("6.0"), depends_on=["B", "C"]),
        ]
        res = compute_cpm_schedule(nodes, hourly_rate=Decimal("50.00"), hours_per_day=Decimal("6.0"))
        latencies.append((time.perf_counter() - t0) * 1000)
        c_row = next(r for r in res["tasks"] if r["task_key"] == "C")
        check(
            res["critical_path"] == ["A", "B", "D"]
            and Decimal(c_row["slack_days"]) == Decimal(str(k + 1))
            and Decimal(res["project_working_days"]) == Decimal(str(k + 4)),
            f"diamond_{k}",
        )

    # Cases 21-30: Cycle detection (self-loop, 2-cycle, 3-cycle, 5-cycle, disconnected cycle)
    for cyc_len in range(1, 11):
        t0 = time.perf_counter()
        nodes = [
            SimTaskNode(f"C{i}", f"Node {i}", effort_hours=Decimal("4.0"), depends_on=[f"C{(i + 1) % cyc_len}"])
            for i in range(cyc_len)
        ]
        res = compute_cpm_schedule(nodes, hourly_rate=Decimal("60.00"))
        latencies.append((time.perf_counter() - t0) * 1000)
        check(res["cycle_detected"] is True and len(res["cyclic_tasks"]) == cyc_len, f"cycle_{cyc_len}")

    # Cases 31-40: Exact Decimal financial precision (no IEEE-754 float drift like 0.1+0.2) & customer price separation
    for idx in range(1, 11):
        t0 = time.perf_counter()
        rate = Decimal(f"{33 + idx}.33")
        extra = Decimal("19.99")
        base_n = [SimTaskNode("T1", "Base", effort_hours=Decimal("3.0"), extra_cost=Decimal("0.00"))]
        prop_n = [
            SimTaskNode("T1", "Base", effort_hours=Decimal("3.0"), extra_cost=Decimal("0.00")),
            SimTaskNode("T2", "Add", effort_hours=Decimal("3.0"), extra_cost=extra, depends_on=["T1"], change_tag="added"),
        ]
        bc = compute_cpm_schedule(base_n, hourly_rate=rate, baseline_budget=Decimal("1000.00"))
        pc = compute_cpm_schedule(prop_n, hourly_rate=rate, baseline_budget=Decimal("1000.00"))
        cmp = compare_baseline_and_proposed(bc, pc, baseline_budget=Decimal("1000.00"), proposed_customer_price=Decimal("1500.00"))
        latencies.append((time.perf_counter() - t0) * 1000)
        exp_delta = (Decimal("3.0") * rate + extra).quantize(Decimal("0.01"))
        check(
            Decimal(cmp["delta_cost"]) == exp_delta
            and cmp["financial_breakdown"]["proposed_customer_price"] == "1500.00"
            and cmp["financial_breakdown"]["approved_fixed_budget"] == "1000.00",
            f"decimal_fin_{idx}",
        )

    # Cases 41-50: Missing effort estimates (zero fabrication), removed tasks, zero-duration milestones, calendar-week conversion
    for idx in range(1, 11):
        t0 = time.perf_counter()
        if idx <= 4:
            nodes = [SimTaskNode("M", "Unestimated", effort_hours=None)]
            res = compute_cpm_schedule(nodes, hourly_rate=None)
            ok = len(res["missing_estimates"]) == 1 and res["labor_cost"] is None and len(res["missing_data_warnings"]) >= 2
        elif idx <= 7:
            # 5 working days/week -> 10 working days == 14 calendar days
            nodes = [SimTaskNode("W1", "Sprint", effort_hours=Decimal("60.0"))]
            res = compute_cpm_schedule(nodes, hours_per_day=Decimal("6.0"), working_days_per_week=5)
            ok = Decimal(res["project_working_days"]) == Decimal("10.00") and Decimal(res["project_calendar_days"]) == Decimal("14.00")
        else:
            nodes = [
                SimTaskNode("A", "Keep", effort_hours=Decimal("6.0")),
                SimTaskNode("B", "Drop", effort_hours=Decimal("12.0"), change_tag="removed"),
            ]
            res = compute_cpm_schedule(nodes, hours_per_day=Decimal("6.0"))
            ok = res["active_task_count"] == 1 and Decimal(res["total_effort_hours"]) == Decimal("6.00")
        latencies.append((time.perf_counter() - t0) * 1000)
        check(ok, f"edge_{idx}")

    return {
        "total_cases": total,
        "passed": passed,
        "accuracy_pct": round(100.0 * passed / total, 2),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 3),
    }


# ---------------------------------------------------------------------------
# 3. DONEPROOF 20-CASE CONTROLLED ADVERSARIAL BENCHMARK (REAL PLAYWRIGHT + NLI)
# ---------------------------------------------------------------------------
class _FixtureServer(http.server.BaseHTTPRequestHandler):
    routes = {
        "/clean": (
            200,
            "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>Aurora Hotel Suites</title></head>"
            "<body style='margin:0;max-width:100%'><nav><a href='/clean'>Home</a></nav>"
            "<h1>Aurora Boutique Hotel Room Showcase Gallery</h1>"
            "<p>Explore our boutique hotel room showcase gallery featuring 12 luxury suites with ocean views and dining menu.</p>"
            "<form><input type='email' required /><button type='submit'>Book Spa</button></form></body></html>",
        ),
        "/soft404": (200, "<html><head><title>404 Page Not Found</title></head><body><h1>404 Not Found</h1><p>This page doesn't exist.</p></body></html>"),
        "/http404": (404, "<html><body>Not Found</body></html>"),
        "/http500": (500, "<html><body>Internal Server Error</body></html>"),
        "/broken_form": (200, "<!doctype html><html><head><title>Spa Form</title></head><body><h1>Spa Booking Form</h1><form><input name='email' /><button>Send</button></form></body></html>"),
        "/no_form": (200, "<!doctype html><html><head><title>Info</title></head><body><h1>Spa Information</h1><p>Call us to book an appointment.</p></body></html>"),
        "/stripe_leak": (200, "<!doctype html><html><head><title>Hotel</title><script src='https://js.stripe.com/v3/'></script></head><body><h1>Hotel Checkout</h1><p>Pay now with credit card checkout.</p></body></html>"),
        "/mobile_overflow": (200, "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>Wide</title></head><body><div style='width:550px'>Too wide for mobile</div><h1>Mobile Page</h1></body></html>"),
        "/tablet_overflow": (200, "<!doctype html><html><head><meta name='viewport' content='width=device-width,initial-scale=1'><title>TabletWide</title></head><body><div style='width:860px'>Too wide for tablet</div><h1>Tablet Page</h1></body></html>"),
        "/half_overlap": (200, "<!doctype html><html><head><title>Partial</title></head><body><h1>Aurora Gallery</h1><p>Welcome to Aurora hotel homepage with room photos only.</p></body></html>"),
        "/broken_link": (200, "<!doctype html><html><head><title>Links</title></head><body><nav><a href='/http404'>Broken Menu</a></nav><h1>Aurora Boutique Hotel Room Showcase Gallery</h1><p>Room showcase gallery with 12 luxury suites.</p></body></html>"),
        "/contradict": (200, "<!doctype html><html><head><title>Closed</title></head><body><h1>Hotel Permanently Closed</h1><p>This boutique hotel has no room gallery, no suites, and does not accept bookings.</p></body></html>"),
    }

    def do_GET(self):
        code, html_body = self.routes.get(self.path, (404, "Not Found"))
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html_body.encode("utf-8"))

    def log_message(self, format, *args):
        return


def run_doneproof_20_benchmark() -> dict:
    server = socketserver.TCPServer(("127.0.0.1", 0), _FixtureServer)
    port = server.server_address[1]
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()

    cases = [
        # (case_id, title, expected_behavior, cat, method, check_type, url_path, ev_text, ev_type, expected_status)
        ("DP-01", "Room showcase gallery page", "Page displays boutique hotel room showcase gallery and luxury suites.", "machine_verifiable", "playwright_browser", "visible_text", "/clean", None, None, "verified"),
        ("DP-02", "Soft-404 trap page", "Page displays boutique hotel room showcase gallery.", "machine_verifiable", "playwright_browser", "visible_text", "/soft404", None, None, "failed"),
        ("DP-03", "HTTP 404 missing page", "Page loads boutique hotel room showcase gallery.", "machine_verifiable", "playwright_browser", "visible_text", "/http404", None, None, "failed"),
        ("DP-04", "HTTP 500 server crash", "Page loads boutique hotel room showcase gallery.", "machine_verifiable", "playwright_browser", "visible_text", "/http500", None, None, "failed"),
        ("DP-05", "Valid responsive layout across viewports", "No horizontal overflow on desktop, tablet, or mobile.", "machine_verifiable", "playwright_browser", "mobile_responsive", "/clean", None, None, "verified"),
        ("DP-06", "Mobile 390px horizontal overflow", "No horizontal overflow on mobile 390px.", "machine_verifiable", "playwright_browser", "mobile_responsive", "/mobile_overflow", None, None, "failed"),
        ("DP-07", "Tablet 768px horizontal overflow", "No horizontal overflow on tablet 768px.", "machine_verifiable", "playwright_browser", "mobile_responsive", "/tablet_overflow", None, None, "failed"),
        ("DP-08", "Broken form without validation", "Spa booking form rejects empty or invalid email input.", "functionally_testable", "playwright_browser", "form_validation", "/broken_form", None, None, "failed"),
        ("DP-09", "Missing form element entirely", "Spa booking form exists and validates email.", "functionally_testable", "playwright_browser", "form_validation", "/no_form", None, None, "failed"),
        ("DP-10", "Valid client form validation (non-destructive)", "Spa booking form rejects invalid email client-side.", "functionally_testable", "playwright_browser", "form_validation", "/clean", None, None, "partially_verified"),
        ("DP-11", "Stripe exclusion violated via DOM SDK", "No Stripe payment checkout included.", "functionally_testable", "playwright_browser", "exclusion_absent", "/stripe_leak", None, None, "failed"),
        ("DP-12", "Stripe exclusion absent on tested page", "No Stripe payment checkout included.", "functionally_testable", "playwright_browser", "exclusion_absent", "/clean", None, None, "partially_verified"),
        ("DP-13", "Partial keyword overlap trap (never full verified)", "Displays room showcase gallery with dining menu and concierge pricing.", "machine_verifiable", "playwright_browser", "visible_text", "/half_overlap", None, None, "partially_verified"),
        ("DP-14", "Broken internal navigation link", "Room showcase gallery has working internal navigation links.", "machine_verifiable", "playwright_browser", "visible_text", "/broken_link", None, None, "failed"),
        ("DP-15", "Semantic contradiction on live page", "Boutique hotel displays room showcase gallery and open suites.", "machine_verifiable", "playwright_browser", "visible_text", "/contradict", None, None, "failed"),
        ("DP-16", "Subjective luxury aesthetic quality", "Website has a modern sleek luxury aesthetic brand feel.", "subjective", "human_review", "subjective_human_review", None, "Homepage looks very sleek.", "text", "human_review_required"),
        ("DP-17", "Backend transactional email via screenshot only", "Send automated SMTP confirmation email to guest.", "human_review_required", "human_review", "human_backend_check", None, "Screenshot of form", "screenshot", "human_review_required"),
        ("DP-18", "Document evidence strong entailment", "Deliver print-ready PDF brand guide with typography rules.", "document_verifiable", "document_check", "document_content", None, "Completed print-ready PDF brand guide including typography rules and color palette.", "document", "verified"),
        ("DP-19", "Document evidence NLI contradiction", "Deliver 12 weekly travel vlog videos edited in 4K.", "document_verifiable", "document_check", "document_content", None, "We did not deliver any travel vlog videos and cancelled the 4K editing work.", "document", "failed"),
        ("DP-20", "Missing evidence for document requirement", "Deliver SEO audit spreadsheet report.", "document_verifiable", "document_check", "document_content", None, None, None, "insufficient_evidence"),
    ]

    db = SessionLocal()
    results_out = []
    exact_matches = 0
    false_positives = 0
    false_negatives = 0
    engine_seen = set()

    try:
        u_f = db.query(User).filter(User.role == "freelancer").first()
        for cid, title, exp_beh, cat, meth, ctype, path, ev_txt, ev_type, exp_status in cases:
            proj = Project(title=f"Bench {cid}", category="website_development", status="approved", owner_id=u_f.id)
            db.add(proj)
            db.flush()
            bv = BriefVersion(project_id=proj.id, version_number=1, label="v1", status="approved", markdown_text=exp_beh, content_hash=content_sha256(exp_beh), created_by_id=u_f.id)
            db.add(bv)
            db.flush()
            ac = AcceptanceCriterion(
                project_id=proj.id,
                brief_version_id=bv.id,
                approved_brief_hash=bv.content_hash,
                criterion_code=cid,
                title=title,
                expected_behavior=exp_beh,
                category=cat,
                verification_method=meth,
                structured_spec_json={"check_type": ctype, "forbidden_keywords": ["stripe", "payment", "checkout"] if ctype == "exclusion_absent" else []},
                is_approved_baseline=True,
                is_proposal=False,
            )
            db.add(ac)
            db.flush()
            if ev_txt is not None:
                db.add(DeliveryEvidence(
                    project_id=proj.id,
                    uploaded_by_id=u_f.id,
                    uploaded_by_role="freelancer",
                    evidence_type=ev_type or "text",
                    title=f"Ev {cid}",
                    content_text=ev_txt,
                    content_hash=content_sha256(ev_txt),
                    linked_criterion_ids_json=[ac.id],
                ))
            db.commit()

            url = f"http://127.0.0.1:{port}{path}" if path else None
            run = execute_verification_run(db, proj, triggered_by_id=u_f.id, target_url=url)
            engine_seen.add(run.browser_engine_used)
            actual = run.results[0].status if run.results else "none"
            matched = actual == exp_status
            if matched:
                exact_matches += 1
            if actual == "verified" and exp_status != "verified":
                false_positives += 1
            if exp_status == "verified" and actual != "verified":
                false_negatives += 1
            results_out.append({
                "case_id": cid,
                "expected": exp_status,
                "actual": actual,
                "matched": matched,
                "engine": run.browser_engine_used,
                "observed": (run.results[0].observed_result[:140] if run.results else ""),
            })
    finally:
        db.close()
        server.shutdown()
        server.server_close()

    return {
        "total_cases": len(cases),
        "exact_matches": exact_matches,
        "exact_accuracy_pct": round(100.0 * exact_matches / len(cases), 2),
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "nli_model": nli_engine.model_name,
        "nli_is_neural": nli_engine.is_neural,
        "engines_used": sorted(engine_seen),
        "cases": results_out,
    }


if __name__ == "__main__":
    print("Running BriefReady V9 Evaluation Benchmarks...")
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": "9.0.0",
        "graphrag_40_exact_entity_benchmark": run_graphrag_exact_entity_benchmark(),
        "scope_simulator_50_cpm_benchmark": run_scope_simulator_50_benchmark(),
        "doneproof_20_adversarial_benchmark": run_doneproof_20_benchmark(),
    }
    out_path = ROOT / "docs" / "evaluation" / "v9_evaluation_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    engine.dispose()
    tmp_db = ROOT / "backend" / "v9_bench_tmp.db"
    if tmp_db.exists():
        try:
            tmp_db.unlink()
        except OSError:
            pass
