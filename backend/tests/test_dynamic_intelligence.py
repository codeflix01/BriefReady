"""BriefReady V3 — Mandatory 13-Scenario Dynamic Intelligence, Anti-Hardcoding & Metamorphic Test Suite.

Verifies genuine context-awareness across distinct requests, unseen domains, dynamic priority
justification, negative exclusion awareness, already-answered elimination, undecided-statement
handling, calendar/semantic conflicts, dynamic DAG execution plans, multi-turn clarification
memory, scope change contradiction detection, per-stage fallback transparency, project memory
isolation, messy Hinglish input, critic audit/correction, and metamorphic invariants.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import networkx as nx
from fastapi.testclient import TestClient

from app.ai.agents.critic_agent import run_independent_critic_and_correction
from app.ai.agents.decision_state_agent import DecisionStateTracker
from app.ai.agents.planning_agent import generate_suggested_plan
from app.ai.orchestrator import orchestrator
from app.ai.retrieval.rag_engine import index_project_record, retrieve_project_memory
from app.database import SessionLocal, init_db
from app.main import app
from app.models.entities import Project, Requirement, User
from app.schemas.contracts import (
    ClarificationItemInput,
    ClarificationQuestionOut,
    RequirementOut,
)
from app.security.auth import hash_password

init_db()
client = TestClient(app)


def _run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# TEST 1: Distinct Website Requests Produce Distinct, Context-Specific Questions
# ---------------------------------------------------------------------------
def test_01_distinct_website_requests():
    cafe_req = (
        "I need a modern website for my neighborhood cafe. Customers should view the menu "
        "and reserve tables. It should work on mobile and launch ASAP."
    )
    gym_req = (
        "Build a website for our fitness gym where members can browse trainer schedules, "
        "book yoga and HIIT classes, and view membership tiers. Users will pay at the gym reception."
    )
    hospital_req = (
        "We need a multi-specialty hospital appointment portal where patients can select a doctor, "
        "book consultation slots, and submit patient intake details securely. Target launch in 2 weeks."
    )

    r_cafe = _run(orchestrator.run_analysis(cafe_req, allow_llm=False))
    r_gym = _run(orchestrator.run_analysis(gym_req, allow_llm=False))
    r_hosp = _run(orchestrator.run_analysis(hospital_req, allow_llm=False))

    q_cafe = {q.question for q in r_cafe.clarification_questions}
    q_gym = {q.question for q in r_gym.clarification_questions}
    q_hosp = {q.question for q in r_hosp.clarification_questions}

    assert q_cafe != q_gym
    assert q_gym != q_hosp
    assert q_cafe != q_hosp

    # Gym must mention gym/trainer/class/membership context — NEVER table reservations or payment gateways
    gym_blob = " ".join(q_gym).lower()
    assert any(k in gym_blob for k in ["gym", "trainer", "class", "membership"])
    assert "table reservation" not in gym_blob
    assert "payment gateway" not in gym_blob

    # Hospital must surface patient privacy / compliance / medical access questions
    hosp_blob = " ".join(q_hosp).lower()
    assert any(k in hosp_blob for k in ["patient", "privacy", "medical", "hipaa", "doctor"])


# ---------------------------------------------------------------------------
# TEST 2: Unfamiliar / Novel / Unseen Domains
# ---------------------------------------------------------------------------
def test_02_novel_unseen_domains():
    wedding_req = (
        "Looking for wedding photography coverage for a 2-day ceremony plus a printed wedding album "
        "and private online photo gallery for family guests. Need a cinematic look."
    )
    industrial_req = (
        "Build an industrial vibration monitoring dashboard for 12 factory motors. "
        "It must ingest sensor readings, display live health status, and send threshold alerts when vibration spikes."
    )

    r_wed = _run(orchestrator.run_analysis(wedding_req, allow_llm=False))
    r_ind = _run(orchestrator.run_analysis(industrial_req, allow_llm=False))

    assert len(r_wed.confirmed_requirements) >= 1
    assert len(r_ind.confirmed_requirements) >= 2

    wed_q_blob = " ".join(q.question.lower() for q in r_wed.clarification_questions)
    ind_q_blob = " ".join(q.question.lower() for q in r_ind.clarification_questions)

    assert any(k in wed_q_blob for k in ["wedding", "album", "format", "revision", "photo", "cinematic"])
    assert any(k in ind_q_blob for k in ["sensor", "mqtt", "threshold", "vibration", "motor", "sampling"])
    assert wed_q_blob != ind_q_blob


# ---------------------------------------------------------------------------
# TEST 3: Dynamic Priority Variation & Customer vs AI Priority Separation
# ---------------------------------------------------------------------------
def test_03_dynamic_priority_variation():
    req_text = (
        "Build a clinic appointment web app with patient intake records and doctor slot booking. "
        "It must launch within 10 days. Maybe add dark mode later if budget allows."
    )
    res = _run(orchestrator.run_analysis(req_text, allow_llm=False))

    # Every requirement and question must carry a non-empty priority_justification
    assert all(r.priority_justification for r in res.requirements)
    assert all(q.priority_justification for q in res.clarification_questions)

    # Optional/future item ('maybe add dark mode later') must NOT be auto-marked high priority
    optional_reqs = [
        r for r in res.requirements
        if "dark mode" in (r.title + " " + (r.source_quote or "")).lower()
        or "maybe" in (r.source_quote or "").lower()
    ]
    assert optional_reqs, "Expected conditional/optional dark mode item to be extracted"
    assert all(r.priority != "high" for r in optional_reqs)

    # Privacy/patient question on a hospital/clinic request must score higher than a generic flexible question
    privacy_qs = [q for q in res.clarification_questions if "privacy" in q.question.lower() or "patient" in q.question.lower()]
    assert privacy_qs and privacy_qs[0].priority == "high"

    # Compare priority on flexible brochure site vs urgent hospital portal
    brochure = _run(
        orchestrator.run_analysis(
            "Build a simple 3-page informational website for my pottery studio. No rush, flexible timeline, budget $800.",
            allow_llm=False,
        )
    )
    high_hosp = sum(1 for q in res.clarification_questions if q.priority == "high")
    high_brochure = sum(1 for q in brochure.clarification_questions if q.priority == "high")
    assert high_hosp >= high_brochure


# ---------------------------------------------------------------------------
# TEST 4: Negative Exclusion Awareness (No Payment Questions When Excluded!)
# ---------------------------------------------------------------------------
def test_04_negative_exclusion_awareness():
    req_text = (
        "Create a website for our fitness studio with class booking and trainer profiles. "
        "We do not need online payments because users will pay at the gym reception. "
        "No user accounts or blog needed."
    )
    res = _run(orchestrator.run_analysis(req_text, allow_llm=False))

    neg_reqs = [r for r in res.requirements if r.requirement_type == "negative_constraint"]
    assert len(neg_reqs) >= 1

    # Confirmed deliverables checklist MUST NOT contain online payments or blog
    deliv_blob = " ".join(d.text.lower() for d in res.brief.deliverables_checklist)
    assert "online payment" not in deliv_blob
    assert "blog" not in deliv_blob

    # Clarification questions MUST NOT ask about payment gateways, Stripe, checkout, or blog
    q_blob = " ".join(q.question.lower() for q in res.clarification_questions)
    for forbidden in ["payment gateway", "stripe", "razorpay", "paypal", "checkout", "blog"]:
        assert forbidden not in q_blob, f"Excluded topic '{forbidden}' leaked into questions!"


# ---------------------------------------------------------------------------
# TEST 5: Already-Answered Elimination & Undecided Statement Preservation
# ---------------------------------------------------------------------------
def test_05_already_answered_elimination():
    # Part A: Already-specified deadline, budget, pages, ownership -> should NOT re-ask those!
    complete_req = (
        "Build a 4-page website (Home, Services, About, Contact) for Apex Dental Clinic with an inquiry form. "
        "We will provide all copy, logo, and clinic photos by May 5. "
        "Target launch date is May 25, 2026 and our fixed budget is $2,500. "
        "Acceptance criteria: works on mobile and desktop with 2 revision rounds."
    )
    res_complete = _run(orchestrator.run_analysis(complete_req, allow_llm=False))
    dims_asked = {q.dimension for q in res_complete.clarification_questions}
    assert "timeline" not in dims_asked, "Timeline was explicitly given and should not be asked again"
    assert "budget" not in dims_asked, "Budget was explicitly given and should not be asked again"

    # Part B: Explicitly UNDECIDED statement ("I haven't decided who will provide the photos")
    # V2 BUG used substring matching (`"photos" in text`) and wrongly marked it resolved!
    undecided_req = (
        "Build a website for my bakery showing our cakes and a contact form. "
        "I haven't decided who will provide the photos yet."
    )
    res_undecided = _run(orchestrator.run_analysis(undecided_req, allow_llm=False))
    assert any(
        "photo" in (r.source_quote or "").lower() and r.status == "unclear"
        for r in res_undecided.requirements
    ), "Explicitly undecided photo ownership must be classified as unclear, never confirmed!"
    assert any(
        "photo" in q.question.lower() or "haven't decided" in q.question.lower()
        for q in res_undecided.clarification_questions
    ), "Undecided photo ownership MUST generate a clarification question!"


# ---------------------------------------------------------------------------
# TEST 6: Ambiguity, Calendar Date Conflict & Semantic Contradiction Detection
# ---------------------------------------------------------------------------
def test_06_ambiguity_and_conflict():
    # Calendar date conflict (V2 only checked weekday names, failed on May 10 vs May 18!)
    cal_conflict_req = (
        "Build a sleek portfolio website for my architecture studio. "
        "Launch by May 10, 2026. I will send the project photos and copy on May 18, 2026."
    )
    res_cal = _run(orchestrator.run_analysis(cal_conflict_req, allow_llm=False))
    assert any("timeline dependency conflict" in c.title.lower() for c in res_cal.conflicts)

    # Positive vs negative scope contradiction
    contra_req = (
        "Build a store website with Stripe integration and credit card payments. "
        "We do not need online payments."
    )
    res_contra = _run(orchestrator.run_analysis(contra_req, allow_llm=False))
    assert len(res_contra.conflicts) >= 1
    assert any(q.resolution_status == "contradicted" and q.priority == "high" for q in res_contra.clarification_questions)


# ---------------------------------------------------------------------------
# TEST 7: Dynamic Execution Plan (Distinct Milestones + Validated Multi-Hop DAG + Exclusions Respected)
# ---------------------------------------------------------------------------
def test_07_dynamic_execution_plan():
    def _mk_req(code: str, title: str, rtype: str = "functional", prio: str = "high") -> Requirement:
        return Requirement(
            id=f"id-{code}",
            project_id="p-1",
            req_code=code,
            title=title,
            description=title,
            category="functional",
            requirement_type=rtype,
            status="confirmed",
            priority=prio,
        )

    logo_plan = generate_suggested_plan(
        "logo_design",
        [
            _mk_req("REQ-001", "Brand color guidelines and mood direction", "deliverable"),
            _mk_req("REQ-002", "Primary vector logo design and monochrome variants", "deliverable"),
            _mk_req("REQ-003", "Social media avatar exports", "non_functional", "medium"),
        ],
        project_title="Solstice Coffee Brand Identity",
    )

    ai_plan = generate_suggested_plan(
        "ai_ml_projects",
        [
            _mk_req("REQ-001", "Sensor MQTT data ingestion pipeline", "functional"),
            _mk_req("REQ-002", "Vibration anomaly detection alerts", "functional"),
            _mk_req("REQ-003", "Factory monitoring dashboard CSV export", "non_functional", "medium"),
            _mk_req("REQ-004", "Online payments not required", "negative_constraint", "high"),
        ],
        project_title="Factory Motor Vibration Telemetry",
    )

    logo_ms_titles = [m["title"] for m in logo_plan["milestones"]]
    ai_ms_titles = [m["title"] for m in ai_plan["milestones"]]
    assert logo_ms_titles != ai_ms_titles, "Different project types must NOT share identical fixed milestone templates!"

    # Validate DAG structure via networkx & ensure multi-hop depth >= 2
    for plan in (logo_plan, ai_plan):
        assert plan["dag_validated"] is True
        G = nx.DiGraph()
        for t in plan["tasks"]:
            G.add_node(t["temp_id"])
            assert t.get("estimated_effort")
            assert t.get("approval_status") == "ai_suggested_pending_review"
            for d in t["depends_on"]:
                G.add_edge(d, t["temp_id"])
        assert nx.is_directed_acyclic_graph(G)
        assert nx.dag_longest_path_length(G) >= 2, "Expected genuine multi-hop task dependencies, not flat T-1 fan-out!"

    # Ensure excluded negative constraint did NOT generate an implementation task
    ai_task_titles = " ".join(t["title"].lower() for t in ai_plan["tasks"])
    assert "payment" not in ai_task_titles


# ---------------------------------------------------------------------------
# TEST 8: Multi-Turn Clarification Memory & Non-Repetition with Readiness Delta
# ---------------------------------------------------------------------------
def test_08_multi_turn_clarification_memory():
    base_req = (
        "Build a website for my fitness gym so members can browse class schedules and book classes. "
        "Make it look modern and launch ASAP."
    )
    r1 = _run(orchestrator.run_analysis(base_req, allow_llm=False))
    assert len(r1.clarification_questions) >= 2

    # Pick timeline & budget questions (if present) + first open question and answer them
    clars: list[ClarificationItemInput] = []
    answered_ids: set[str] = set()
    for q in r1.clarification_questions[:3]:
        if q.dimension == "timeline":
            ans = "Exact target launch date is June 20, 2026."
        elif q.dimension == "budget":
            ans = "Our approved budget is $3,000."
        else:
            ans = "No online payments needed — users will pay at the gym reception; staff approves bookings manually."
        clars.append(ClarificationItemInput(question_id=q.id, question=q.question, answer=ans, answer_type="custom"))
        answered_ids.add(q.decision_id)

    r2 = _run(
        orchestrator.run_analysis(
            base_req,
            clarifications=clars,
            allow_llm=False,
            previous_readiness_score=r1.readiness.score,
        )
    )

    # Answered decision IDs MUST NOT reappear in r2
    r2_ids = {q.decision_id for q in r2.clarification_questions}
    assert answered_ids.isdisjoint(r2_ids), "Previously answered questions must NEVER be repeated!"

    # Readiness should improve and expose transparent delta & what_changed
    assert r2.readiness.score > r1.readiness.score
    assert r2.readiness.score_delta is not None and r2.readiness.score_delta > 0
    assert len(r2.metadata.what_changed) >= 1


# ---------------------------------------------------------------------------
# TEST 9: Scope Change Intelligence Against Approved Baseline Exclusion
# ---------------------------------------------------------------------------
def test_09_scope_change_intelligence():
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "v3_scope_freelancer@briefready-test.com",
            "full_name": "V3 Scope Freelancer",
            "password": "StrongPassword123!",
            "role": "freelancer",
        },
    )
    if reg.status_code == 201:
        token = reg.json()["access_token"]
    else:
        token = client.post(
            "/api/auth/login",
            json={"email": "v3_scope_freelancer@briefready-test.com", "password": "StrongPassword123!"},
        ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    proj_resp = client.post(
        "/api/projects",
        headers=headers,
        json={
            "title": "Pulse Fitness Studio Portal",
            "customer_name": "Neha",
            "category": "website_development",
            "initial_request": "Build a website for our gym with class schedules and booking. We do not need online payments because users pay at the gym reception.",
            "analyse_immediately": True,
        },
    )
    assert proj_resp.status_code == 201
    pid = proj_resp.json()["project"]["id"]

    # Generate dynamic plan & check DAG metadata
    plan_resp = client.post(f"/api/projects/{pid}/generate-plan", headers=headers)
    assert plan_resp.status_code == 201
    assert plan_resp.json()["dag_validated"] is True

    # Submit contradictory scope change reversing the payment exclusion
    chg = client.post(
        f"/api/projects/{pid}/changes",
        headers=headers,
        json={"request_text": "Actually we now want to add Stripe online payment checkout for memberships."},
    )
    assert chg.status_code == 201
    assert chg.json()["classification"] == "contradictory_requirement"
    assert len(chg.json()["decisions_required"]) >= 2


# ---------------------------------------------------------------------------
# TEST 10: Per-Stage Fallback Transparency
# ---------------------------------------------------------------------------
def test_10_fallback_transparency():
    res = _run(
        orchestrator.run_analysis(
            "Build a small clinic booking site with doctor list and appointment slots.",
            allow_llm=False,
        )
    )
    assert res.metadata.used_fallback is True
    assert res.metadata.processing_mode == "deterministic_fallback"
    assert res.metadata.stage_modes["extraction"] == "deterministic_fallback"
    assert res.metadata.stage_modes["clarification"] == "deterministic_fallback"
    assert "critic" in res.metadata.stage_modes
    assert res.metadata.embedding_is_neural is True
    assert res.metadata.nli_is_neural is True
    assert res.metadata.fallback_notice and "Fallback mode active" in res.metadata.fallback_notice


# ---------------------------------------------------------------------------
# TEST 11: Project Memory Isolation (Zero Cross-Project & Private-Note Leakage)
# ---------------------------------------------------------------------------
def test_11_project_memory_isolation():
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email == "v3_iso@briefready-test.com").first()
        if not u:
            u = User(email="v3_iso@briefready-test.com", full_name="V3 Iso", password_hash=hash_password("StrongPass123!"), role="freelancer")
            db.add(u)
            db.flush()
        p1 = Project(owner_id=u.id, title="Project Alpha Clinic", category="website_development")
        p2 = Project(owner_id=u.id, title="Project Beta Robotics", category="ai_ml_projects")
        db.add_all([p1, p2])
        db.flush()

        index_project_record(db, p1.id, "comment", "c1", "SHARED_ALPHA_TOKEN: Patient appointment slots open 9am-5pm.", visibility="shared")
        index_project_record(db, p1.id, "comment", "c2", "SECRET_FREELANCER_MARGIN: Internal markup is 45%.", visibility="freelancer_only")
        index_project_record(db, p2.id, "comment", "c3", "BETA_PROPRIETARY_CODE: Lidar firmware v4.2.", visibility="shared")
        db.commit()

        cust_hits = retrieve_project_memory(db, p1.id, "internal markup margin lidar firmware appointments", viewer_role="customer", top_k=10)
        cust_blob = " ".join(h["content"] for h in cust_hits)
        assert "SHARED_ALPHA_TOKEN" in cust_blob
        assert "SECRET_FREELANCER_MARGIN" not in cust_blob
        assert "BETA_PROPRIETARY_CODE" not in cust_blob
    finally:
        db.close()


# ---------------------------------------------------------------------------
# TEST 12: Multilingual / Hinglish Messy Real-World Input
# ---------------------------------------------------------------------------
def test_12_multilingual_messy_input():
    hinglish_req = (
        "Hi sir, mujhe apne bakery ke liye ek modern website banwana hai. "
        "Cake catalog aur inquiry form chahiye. Online payment nahi chahiye. "
        "Budget 25000 INR hai, thoda jaldi chahiye."
    )
    res = _run(orchestrator.run_analysis(hinglish_req, allow_llm=False))
    assert "hinglish" in res.metadata.domain_profile.get("detected_languages", [])
    assert any(r.category == "budget" and r.status == "confirmed" for r in res.requirements)
    assert any(r.requirement_type == "negative_constraint" and "payment" in r.title.lower() for r in res.requirements)
    assert any(r.status == "unclear" and "jaldi" in (r.source_quote or "").lower() for r in res.requirements)
    q_blob = " ".join(q.question.lower() for q in res.clarification_questions)
    assert "payment gateway" not in q_blob


# ---------------------------------------------------------------------------
# TEST 13: Anti-Hardcoding Regression + Independent Critic Defect Interception
# ---------------------------------------------------------------------------
def test_13_anti_hardcoding_and_critic_interception():
    # A: Verify clarity_agent does NOT verbatim-copy static KB questionnaire strings
    kb_path = Path(__file__).resolve().parents[2] / "knowledge_base" / "website_development.json"
    kb_data = json.loads(kb_path.read_text(encoding="utf-8"))
    kb_verbatim_qs = {d["question"] for d in kb_data.get("important_decisions", [])}

    res = _run(
        orchestrator.run_analysis(
            "Build a website for our veterinary clinic with pet appointment scheduling and vaccination guides.",
            allow_llm=False,
        )
    )
    generated_qs = {q.question for q in res.clarification_questions}
    assert generated_qs.isdisjoint(kb_verbatim_qs), "V3 must NEVER emit verbatim static KB questionnaire strings!"

    # B: Verify Independent Critic (Stages 7-8) catches & fixes injected defects in 1 bounded round
    text = "Build a yoga studio website with class schedules. We do not need online payments."
    tracker = DecisionStateTracker(
        original_text=text,
        sentences=[{"text": text, "start": 0, "end": len(text)}],
        requirements=[],
        clarifications=[],
    )
    bad_req = RequirementOut(
        id="REQ-001",
        req_code="REQ-001",
        title="Modern design",
        description="Vague aesthetic",
        category="design",
        requirement_type="design",
        status="confirmed",
        source_quote="modern",
        exact_match_verified=False,
    )
    bad_q = ClarificationQuestionOut(
        id="dec_bad_pay",
        decision_id="dec_bad_pay",
        question_code="Q-001",
        question="Which payment gateway (Stripe or Razorpay) should we integrate for online payments?",
        simple_question="Which payment gateway do you prefer?",
        priority="high",
        reason="Payments",
        dimension="functional_requirements",
    )
    audited_reqs, _, audited_qs, summary, _ = _run(
        run_independent_critic_and_correction(
            original_text=text,
            requirements=[bad_req],
            missing_decisions=[],
            questions=[bad_q],
            conflicts=[],
            tracker=tracker,
            allow_llm_critic=False,
        )
    )
    assert audited_reqs[0].status == "unclear", "Critic must downgrade unverified confirmed requirement!"
    assert len(audited_qs) == 0, "Critic must remove question about explicitly excluded online payments!"
    assert summary["issues_found_count"] >= 2
    assert summary["corrections_applied_count"] >= 2
    assert summary["rounds_run"] == 1


# ---------------------------------------------------------------------------
# TEST 14: Metamorphic Accuracy Invariants (Flip Tests)
# ---------------------------------------------------------------------------
def test_14_metamorphic_flip_invariants():
    # Flip 1: "include online payments" <-> "do not need online payments"
    req_with_pay = "Build a tutoring portal with session booking and online payments via Stripe."
    req_no_pay = "Build a tutoring portal with session booking. We do not need online payments."
    r_pos = _run(orchestrator.run_analysis(req_with_pay, allow_llm=False))
    r_neg = _run(orchestrator.run_analysis(req_no_pay, allow_llm=False))

    assert any("payment" in r.title.lower() and r.requirement_type != "negative_constraint" for r in r_pos.confirmed_requirements)
    assert not any("payment" in r.title.lower() and r.requirement_type != "negative_constraint" for r in r_neg.confirmed_requirements)
    assert any(r.requirement_type == "negative_constraint" and "payment" in r.title.lower() for r in r_neg.requirements)

    # Flip 2: "ASAP" <-> explicit date "by 2026-09-15"
    req_asap = "Build a dentist website with appointment booking. Deliver ASAP."
    req_dated = "Build a dentist website with appointment booking. Deliver by 2026-09-15."
    r_asap = _run(orchestrator.run_analysis(req_asap, allow_llm=False))
    r_dated = _run(orchestrator.run_analysis(req_dated, allow_llm=False))

    assert any(q.dimension == "timeline" for q in r_asap.clarification_questions)
    assert not any(q.dimension == "timeline" for q in r_dated.clarification_questions)
    assert r_dated.readiness.score > r_asap.readiness.score
