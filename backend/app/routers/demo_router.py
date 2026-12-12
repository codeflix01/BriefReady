"""Isolated Judge Demo Workspace generator for effortless rubric evaluation."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.ai.agents.briefdna_engine import build_or_refresh_briefdna
from app.ai.agents.doneproof_engine import derive_acceptance_criteria_from_approved_brief
from app.ai.agents.scope_simulator_engine import (
    compute_baseline_fingerprint,
    compute_cpm_schedule,
    estimate_task_hours,
)
from app.config import get_settings
from app.database import get_db
from app.models.entities import (
    BriefApproval,
    BriefVersion,
    ClarificationAnswer,
    ClarificationQuestion,
    Milestone,
    Project,
    ProjectMember,
    Requirement,
    RequirementEvidence,
    ScopeSimulation,
    SourceDocument,
    Task,
    TaskDependency,
    User,
)
from app.security.auth import (
    content_sha256,
    create_session_token,
    get_client_ip,
    hash_password,
    log_audit,
    rate_limiter,
)

router = APIRouter(prefix="/api", tags=["Judge Demo"])


@router.post("/demo/judge-workspace", status_code=status.HTTP_201_CREATED)
def create_isolated_judge_workspace(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Provision a clean, isolated per-session demo project seeded with BriefDNA, Scope Simulator & DoneProof."""
    settings = get_settings()
    client_ip = get_client_ip(request)
    rate_limiter.check(f"judge_demo:{client_ip}", limit=15)

    tag = uuid.uuid4().hex[:8]
    fl_email = f"judge.freelancer.{tag}@demo-briefready.example.com"
    cu_email = f"judge.customer.{tag}@demo-briefready.example.com"
    fl_pw = secrets.token_urlsafe(12)
    cu_pw = secrets.token_urlsafe(12)

    freelancer = User(
        email=fl_email,
        full_name="Demo Freelancer (Judge Review)",
        password_hash=hash_password(fl_pw),
        role="freelancer",
        organization="BriefReady Evaluation Studio",
        is_demo=True,
    )
    customer = User(
        email=cu_email,
        full_name="Demo Cafe Owner (Judge Client)",
        password_hash=hash_password(cu_pw),
        role="customer",
        organization="Roast & Crumb Cafe",
        is_demo=True,
    )
    db.add_all([freelancer, customer])
    db.flush()

    orig_text = (
        "Hi, we need a responsive website for Roast & Crumb Cafe. "
        "Customers should view the seasonal menu and submit table reservation inquiries. "
        "Please exclude online payment checkout because guests pay at the counter. "
        "Launch deadline is July 20, 2026 within a budget of $2,400. "
        "Client will provide bakery photographs. Includes 2 rounds of revisions."
    )
    proj = Project(
        title=f"Roast & Crumb Cafe Portal (Demo {tag.upper()})",
        customer_name=customer.full_name,
        customer_email=cu_email,
        category="website_development",
        expected_delivery="July 20, 2026",
        status="approved",
        readiness_score=84.0,
        readiness_breakdown={"label": "Execution Ready (Demo Seeded)", "score": 84.0},
        owner_id=freelancer.id,
    )
    db.add(proj)
    db.flush()

    db.add_all(
        [
            ProjectMember(project_id=proj.id, user_id=freelancer.id, role="freelancer"),
            ProjectMember(project_id=proj.id, user_id=customer.id, role="customer"),
        ]
    )

    src1 = SourceDocument(
        project_id=proj.id,
        source_code="SRC-001",
        source_type="text",
        title="Initial Customer Request",
        content_text=orig_text,
        extraction_status="completed",
        visibility="shared",
        uploaded_by_id=freelancer.id,
    )
    src2 = SourceDocument(
        project_id=proj.id,
        source_code="SRC-002",
        source_type="text",
        title="Follow-up Client Email Note",
        content_text=(
            "Quick update from marketing: we might want to target July 10, 2026 instead of July 20, 2026 "
            "and confirm menu PDF upload compatibility."
        ),
        extraction_status="completed",
        visibility="shared",
        uploaded_by_id=customer.id,
    )
    db.add_all([src1, src2])
    db.flush()

    req_specs = [
        ("REQ-001", "Responsive cafe website", "functional", "deliverable", "confirmed", "responsive website for Roast & Crumb Cafe", src1.id, "SRC-001"),
        ("REQ-002", "Seasonal menu showcase", "functional", "deliverable", "confirmed", "view the seasonal menu", src1.id, "SRC-001"),
        ("REQ-003", "Table reservation inquiry form", "functional", "deliverable", "confirmed", "submit table reservation inquiries", src1.id, "SRC-001"),
        ("REQ-004", "Online payment checkout not required", "constraints", "negative_constraint", "confirmed", "exclude online payment checkout", src1.id, "SRC-001"),
        ("REQ-005", "Target launch July 20, 2026", "timeline", "timeline", "confirmed", "July 20, 2026", src1.id, "SRC-001"),
    ]
    req_objs: list[Requirement] = []
    for code, title, cat, rtype, st, quote, sid, scode in req_specs:
        r = Requirement(
            project_id=proj.id,
            req_code=code,
            title=title,
            description=f"Verified requirement extracted from {scode}: '{quote}'.",
            category=cat,
            requirement_type=rtype,
            status=st,
            priority="high",
            semantic_support="supported",
            requires_human_review=False,
        )
        db.add(r)
        db.flush()
        db.add(
            RequirementEvidence(
                requirement_id=r.id,
                source_id=sid,
                source_code=scode,
                source_quote=quote,
                exact_match_verified=True,
                nli_label="entailment",
                nli_confidence=0.95,
            )
        )
        req_objs.append(r)

    cq = ClarificationQuestion(
        project_id=proj.id,
        question_code="Q-001",
        decision_id="dec_hosting_domain_demo",
        question_text="Should the table reservation form email inquiries directly to your cafe manager inbox?",
        simple_question_text="Where should reservation requests be sent?",
        reason="Ensures form notifications route to active staff without third-party POS fees.",
        dimension="integrations",
        priority="medium",
        status="answered",
        suggested_options=["Email cafe manager", "Store in dashboard only"],
    )
    db.add(cq)
    db.flush()
    db.add(
        ClarificationAnswer(
            question_id=cq.id,
            project_id=proj.id,
            answered_by_id=customer.id,
            answered_by_role="customer",
            answer_type="custom",
            answer_text="Yes, send them directly to manager@roastandcrumb.local.",
        )
    )

    brief_json = {
        "project_title": f"{proj.title} — Approved Brief",
        "project_objective": "Deliver a responsive cafe website featuring seasonal menus and reservation inquiries without online payment processing.",
        "confirmed_scope": [
            {"text": "Responsive cafe website", "provenance": "customer_stated", "source_quote": "responsive website for Roast & Crumb Cafe"},
            {"text": "Seasonal menu showcase", "provenance": "customer_stated", "source_quote": "view the seasonal menu"},
            {"text": "Table reservation inquiry form", "provenance": "customer_stated", "source_quote": "submit table reservation inquiries"},
        ],
        "confirmed_functional_requirements": [
            {"text": "Seasonal menu showcase", "provenance": "customer_stated", "source_quote": "view the seasonal menu"},
            {"text": "Table reservation inquiry form", "provenance": "customer_stated", "source_quote": "submit table reservation inquiries"},
        ],
        "confirmed_non_functional_requirements": [
            {"text": "Mobile responsive layout across viewports", "provenance": "customer_stated", "source_quote": "responsive website"}
        ],
        "deliverables_checklist": [
            {"text": "Responsive cafe website", "provenance": "customer_stated", "source_quote": "responsive website for Roast & Crumb Cafe"},
            {"text": "Seasonal menu showcase", "provenance": "customer_stated", "source_quote": "view the seasonal menu"},
            {"text": "Table reservation inquiry form", "provenance": "customer_stated", "source_quote": "submit table reservation inquiries"},
        ],
        "design_preferences": "Warm editorial cafe visual identity",
        "constraints": [
            {"text": "Online payment checkout not required (excluded)", "provenance": "customer_stated", "source_quote": "exclude online payment checkout"},
            {"text": "Includes 2 rounds of revisions", "provenance": "customer_stated", "source_quote": "Includes 2 rounds of revisions"},
        ],
        "responsibilities": "Client will provide bakery photographs",
        "deadline": "July 20, 2026",
        "budget": "$2,400",
        "acceptance_criteria": "Seasonal menu renders clearly on mobile/desktop; reservation inquiry form works; online checkout remains excluded.",
        "dependencies": ["Bakery photography assets from client"],
        "open_decisions": [],
        "clarification_questions": [],
    }
    brief_md = f"# {brief_json['project_title']}\n\n## Deadline\nJuly 20, 2026\n\n## Budget\n$2,400\n"
    bv = BriefVersion(
        project_id=proj.id,
        version_number=1,
        label="Approved v1 (Demo Baseline)",
        status="approved",
        content_json=brief_json,
        markdown_text=brief_md,
        content_hash=content_sha256(brief_md),
        source_references=["SRC-001", "SRC-002"],
        created_by_id=freelancer.id,
        created_by_label=freelancer.full_name,
    )
    db.add(bv)
    db.flush()

    db.add_all(
        [
            BriefApproval(brief_version_id=bv.id, project_id=proj.id, user_id=freelancer.id, user_role="freelancer", user_name=freelancer.full_name, note="Demo freelancer baseline sign-off"),
            BriefApproval(brief_version_id=bv.id, project_id=proj.id, user_id=customer.id, user_role="customer", user_name=customer.full_name, note="Demo customer baseline sign-off"),
        ]
    )

    m1 = Milestone(project_id=proj.id, title="Architecture & Design", description="Responsive layout & menu data model", sequence_order=1, status="in_progress")
    m2 = Milestone(project_id=proj.id, title="Reservation Flow & QA", description="Inquiry form & mobile verification", sequence_order=2, status="pending")
    db.add_all([m1, m2])
    db.flush()

    t1 = Task(project_id=proj.id, milestone_id=m1.id, requirement_id=req_objs[0].id, title="Build responsive cafe shell", description="Landing layout + navigation", status="completed", priority="high", weight=1.5, estimated_effort="8h", customer_visible=True)
    t2 = Task(project_id=proj.id, milestone_id=m1.id, requirement_id=req_objs[1].id, title="Implement seasonal menu showcase", description="Category filter + menu cards", status="in_progress", priority="high", weight=2.0, estimated_effort="12h", customer_visible=True)
    t3 = Task(project_id=proj.id, milestone_id=m2.id, requirement_id=req_objs[2].id, title="Build reservation inquiry form", description="Email notification inquiry handler", status="pending", priority="high", weight=1.5, estimated_effort="10h", customer_visible=True)
    t4 = Task(project_id=proj.id, milestone_id=m2.id, title="Cross-device QA & DoneProof readiness", description="Verify mobile breakpoints & exclusion checks", status="pending", priority="medium", weight=1.0, estimated_effort="6h", customer_visible=True)
    db.add_all([t1, t2, t3, t4])
    db.flush()

    d1 = TaskDependency(task_id=t2.id, depends_on_task_id=t1.id)
    d2 = TaskDependency(task_id=t3.id, depends_on_task_id=t2.id)
    d3 = TaskDependency(task_id=t4.id, depends_on_task_id=t3.id)
    db.add_all([d1, d2, d3])
    db.flush()

    # Build Round 3 Knowledge Graph + Cross-doc conflict (July 20 vs July 10 in SRC-002!)
    build_or_refresh_briefdna(db, proj)

    # Seed baseline Scope Simulation
    from decimal import Decimal

    task_list = [t1, t2, t3, t4]
    dep_list = [d1, d2, d3]
    dep_map = {t2.id: [t1.id], t3.id: [t2.id], t4.id: [t3.id]}
    t_dicts = [
        {"id": t.id, "title": t.title, "hours": estimate_task_hours(t)[0], "depends_on": dep_map.get(t.id, [])}
        for t in task_list
    ]
    fp = compute_baseline_fingerprint(proj, bv, task_list, dep_list)
    sim_res = compute_cpm_schedule(
        t_dicts,
        team_size=1,
        daily_capacity_hours=Decimal("6.00"),
        hourly_rate=Decimal("55.00"),
        buffer_pct=Decimal("15.00"),
    )
    db.add(
        ScopeSimulation(
            project_id=proj.id,
            created_by_id=freelancer.id,
            creator_role="freelancer",
            name="Baseline Schedule & Cost (1 Dev)",
            scenario_type="baseline",
            baseline_brief_version_id=bv.id,
            baseline_fingerprint=fp,
            team_size=1,
            daily_capacity_hours=6.0,
            freelancer_internal_rate_per_hour=35.0,
            customer_quoted_rate_per_hour=55.0,
            buffer_pct=15.0,
            baseline_duration_days=float(sim_res["buffered_duration_days"]),
            simulated_duration_days=float(sim_res["buffered_duration_days"]),
            baseline_cost=float(sim_res["total_cost"]),
            simulated_cost=float(sim_res["total_cost"]),
            critical_path_task_ids=sim_res["critical_path_task_ids"],
            schedule_result_json=sim_res,
            is_shared_with_customer=True,
            is_stale=False,
        )
    )

    # Derive DoneProof criteria cleanly from mutually approved Brief v1
    derive_acceptance_criteria_from_approved_brief(db, proj)

    token, expires_at = create_session_token(
        db,
        freelancer,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_ip,
    )
    log_audit(db, "judge_demo_created", "project", proj.id, project_id=proj.id, user_id=freelancer.id)
    db.commit()

    is_prod = settings.app_env.lower() == "production"
    response.set_cookie(
        key="briefready_session",
        value=token,
        httponly=True,
        samesite="none" if is_prod else "lax",
        secure=is_prod,
        max_age=settings.session_expire_hours * 3600,
    )
    return {
        "project_id": proj.id,
        "workspace_path": f"/projects/{proj.id}",
        "portal_path": f"/portal/{proj.id}",
        "access_token": token,
        "expires_at": expires_at.isoformat(),
        "user": {
            "id": freelancer.id,
            "email": freelancer.email,
            "full_name": freelancer.full_name,
            "role": freelancer.role,
            "organization": freelancer.organization,
            "is_demo": True,
        },
        "customer_demo_credentials": {
            "email": cu_email,
            "password": cu_pw,
            "note": "Use these credentials in a separate incognito window to test dual-role customer portal approvals & DoneProof sign-off.",
        },
    }
