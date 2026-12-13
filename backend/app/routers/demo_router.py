"""Isolated, repeatable Judge Demo workspace provisioning for BriefReady V9.

Creates a fresh per-session Freelancer + Customer pair (`is_demo=True`) with two connected
lifecycle projects so judges can explore every core feature and V9 innovation cleanly
without interfering with real user accounts or other concurrent sessions.
"""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.agents.brief_agent import render_brief_markdown
from app.ai.agents.briefdna_engine import detect_cross_document_conflicts, sync_project_graph
from app.ai.agents.doneproof_engine import generate_acceptance_criteria_from_brief
from app.ai.agents.scope_simulator_engine import (
    capture_project_snapshot,
    compare_baseline_and_proposed,
    compute_canonical_baseline_fingerprint,
    compute_cpm_schedule,
    compute_scenario_content_hash,
)
from app.ai.models.neural_models import EMBEDDING_DIM, embedding_engine
from app.ai.agents.scope_simulator_engine import SimTaskNode
from app.config import get_settings
from app.database import get_db
from app.models.entities import (
    AlignmentFinding,
    AlignmentRun,
    BriefApproval,
    BriefVersion,
    ChangeRequest,
    ClarificationAnswer,
    ClarificationQuestion,
    Milestone,
    PerspectiveSubmission,
    Project,
    ProjectEmbedding,
    ProjectMember,
    Requirement,
    RequirementEvidence,
    ScopeSimulation,
    SimulationTaskOverride,
    SourceDocument,
    Task,
    TaskDependency,
    User,
)
from app.schemas.contracts import AuthResponse, BriefSectionItem, GeneratedBriefOut, UserOut
from app.security.auth import (
    content_sha256,
    create_session_token,
    get_client_ip,
    get_current_user,
    get_optional_user,
    hash_password,
    log_audit,
    rate_limiter,
)

router = APIRouter(prefix="/api/demo", tags=["Judge Demo"])

_DEMO_EMAIL_RE = re.compile(r"^judge\.(freelancer|customer)\.([a-f0-9]{8})@demo-briefready\.example\.com$")


class JudgeWorkspaceRequest(BaseModel):
    role: Literal["freelancer", "customer"] = "freelancer"
    login: bool = True


class DemoSwitchRoleRequest(BaseModel):
    role: Literal["freelancer", "customer"]
    project_id: Optional[str] = None


def extract_demo_workspace_tag(email: Optional[str]) -> Optional[str]:
    if not email:
        return None
    m = _DEMO_EMAIL_RE.match(email.lower().strip())
    return m.group(2) if m else None


def _resolve_existing_demo_workspace(
    db: Session,
    current_user: User,
    target_role: Literal["freelancer", "customer"],
    preferred_project_id: Optional[str] = None,
) -> tuple[User, str, str, str, str]:
    """Resolve the caller's connected isolated demo pair & projects cleanly without exposing other workspaces."""
    if not current_user.is_demo:
        raise HTTPException(status_code=403, detail="Demo role switching is restricted to isolated Judge Demo sessions.")
    tag = extract_demo_workspace_tag(current_user.email)
    if not tag:
        raise HTTPException(status_code=403, detail="Invalid demo workspace identity.")

    fl_email = f"judge.freelancer.{tag}@demo-briefready.example.com"
    cu_email = f"judge.customer.{tag}@demo-briefready.example.com"
    freelancer = db.query(User).filter(User.email == fl_email, User.is_demo.is_(True)).first()
    customer = db.query(User).filter(User.email == cu_email, User.is_demo.is_(True)).first()
    if not freelancer or not customer:
        raise HTTPException(status_code=404, detail="Connected demo workspace pair could not be resolved.")

    target_user = freelancer if target_role == "freelancer" else customer
    workspace_projects = (
        db.query(Project)
        .filter(Project.owner_id == freelancer.id)
        .order_by(Project.created_at.asc())
        .all()
    )
    if not workspace_projects:
        raise HTTPException(status_code=404, detail="No demo workspace projects found.")

    proj1_id = workspace_projects[0].id
    proj2_id = workspace_projects[1].id if len(workspace_projects) > 1 else workspace_projects[0].id
    active_proj_id = proj1_id

    if preferred_project_id:
        allowed_ids = {p.id for p in workspace_projects}
        if preferred_project_id not in allowed_ids:
            raise HTTPException(status_code=403, detail="Cannot switch into a project outside your isolated demo workspace.")
        both_members = (
            db.query(ProjectMember)
            .filter(
                ProjectMember.project_id == preferred_project_id,
                ProjectMember.user_id.in_([freelancer.id, customer.id]),
            )
            .count()
        )
        if both_members < 2:
            raise HTTPException(status_code=403, detail="Both demo roles must belong to the selected demo project.")
        active_proj_id = preferred_project_id

    return target_user, proj1_id, proj2_id, active_proj_id, tag


def _issue_demo_session_response(
    db: Session,
    request: Request,
    response: Response,
    active_user: User,
    role: Literal["freelancer", "customer"],
    proj1_id: str,
    proj2_id: str,
    active_proj_id: str,
    tag: str,
    audit_action: str,
    do_login: bool = True,
) -> dict:
    workspace_url = f"/projects/{active_proj_id}" if role == "freelancer" else f"/portal/{active_proj_id}"
    auth_payload = None
    if do_login:
        client_ip = get_client_ip(request)
        token, expires_at = create_session_token(
            db,
            active_user,
            user_agent=request.headers.get("user-agent"),
            ip_address=client_ip,
        )
        log_audit(db, audit_action, "project", active_proj_id, project_id=active_proj_id, user_id=active_user.id, ip_address=client_ip)
        db.commit()
        settings = get_settings()
        is_prod = settings.app_env.lower() == "production"
        response.set_cookie(
            key="briefready_session",
            value=token,
            httponly=True,
            samesite="none" if is_prod else "lax",
            secure=is_prod,
            max_age=settings.session_expire_hours * 3600,
        )
        auth_payload = AuthResponse(
            access_token=token,
            expires_at=expires_at,
            user=UserOut(
                id=active_user.id,
                email=active_user.email,
                full_name=active_user.full_name,
                role=active_user.role,
                organization=active_user.organization,
                is_demo=active_user.is_demo,
                created_at=active_user.created_at,
            ),
        )

    return {
        "active_role": role,
        "project_id": proj1_id,
        "secondary_project_id": proj2_id,
        "current_project_id": active_proj_id,
        "workspace_url": workspace_url,
        "demo_workspace_id": tag,
        "role_switching_enabled": True,
        "auth": auth_payload,
    }


def _batch_index_embeddings(db: Session, project_id: str, records: list[tuple[str, str, str, str]]) -> None:
    """Batch-compute embeddings for seeded demo records in one call (shared/freelancer_only respected)."""
    if not records:
        return
    texts = [r[2] for r in records]
    try:
        vecs = embedding_engine.embed_batch(texts)
    except Exception:
        vecs = [embedding_engine.embed_one(t) for t in texts]
    for (rec_type, rec_id, txt, vis), vec in zip(records, vecs):
        db.add(
            ProjectEmbedding(
                project_id=project_id,
                record_type=rec_type,
                record_id=rec_id,
                visibility=vis,
                content_text=txt[:4000],
                embedding_json=vec,
                embedding_model=embedding_engine.model_name,
                embedding_dim=EMBEDDING_DIM,
            )
        )


def _make_req(
    db: Session,
    project_id: str,
    src_id: str,
    req_code: str,
    title: str,
    description: str,
    category: str,
    req_type: str,
    status_val: str,
    quote: str,
    full_src_text: str,
    priority: str = "high",
    uncertainty_reason: str | None = None,
) -> Requirement:
    idx = full_src_text.lower().find(quote.lower())
    s_start = idx if idx != -1 else 0
    s_end = s_start + len(quote) if idx != -1 else len(quote)
    r = Requirement(
        project_id=project_id,
        req_code=req_code,
        title=title,
        description=description,
        category=category,
        requirement_type=req_type,
        status=status_val,
        priority=priority,
        priority_source="customer_confirmed" if status_val == "confirmed" else "ai_suggested",
        uncertainty_reason=uncertainty_reason,
        provenance="customer_stated",
        semantic_support="supported" if status_val == "confirmed" else "partial",
        verification_label="Verified" if status_val == "confirmed" else "Needs Clarification",
        requires_human_review=(status_val != "confirmed"),
    )
    db.add(r)
    db.flush()
    db.add(
        RequirementEvidence(
            requirement_id=r.id,
            source_id=src_id,
            source_code="SRC-001",
            source_quote=full_src_text[s_start:s_end] if idx != -1 else quote,
            char_start=s_start,
            char_end=s_end,
            page_number=1,
            exact_match_verified=(idx != -1),
            nli_label="entailment" if status_val == "confirmed" else "neutral",
            nli_confidence=0.92 if status_val == "confirmed" else 0.61,
        )
    )
    return r


@router.post("/judge-workspace")
def create_judge_demo_workspace(
    payload: JudgeWorkspaceRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: Optional[User] = Depends(get_optional_user),
):
    """Provision or reuse an isolated per-session dual-role Judge Demo workspace with V9 modules populated."""
    client_ip = get_client_ip(request)
    rate_limiter.check(f"demo_workspace:{client_ip}", limit=25, window_seconds=60)

    # Prevent duplicate provisioning when an authenticated demo judge re-clicks Demo buttons
    if current_user is not None and current_user.is_demo:
        existing_tag = extract_demo_workspace_tag(current_user.email)
        if existing_tag:
            target_user, p1_id, p2_id, active_p_id, tag = _resolve_existing_demo_workspace(db, current_user, payload.role)
            return _issue_demo_session_response(
                db, request, response, target_user, payload.role, p1_id, p2_id, active_p_id, tag,
                audit_action="demo_workspace_reused", do_login=payload.login,
            )

    tag = uuid.uuid4().hex[:8]
    fl_email = f"judge.freelancer.{tag}@demo-briefready.example.com"
    cu_email = f"judge.customer.{tag}@demo-briefready.example.com"
    fl_pass = f"DemoFl!{secrets.token_hex(3)}"
    cu_pass = f"DemoCu!{secrets.token_hex(3)}"

    freelancer = User(
        email=fl_email,
        full_name="Alex Rivera (Demo Freelancer)",
        password_hash=hash_password(fl_pass),
        role="freelancer",
        organization="Northstar Web Studio",
        is_demo=True,
    )
    customer = User(
        email=cu_email,
        full_name="Maya Patel (Demo Customer)",
        password_hash=hash_password(cu_pass),
        role="customer",
        organization="Roast & Crumb Bakery",
        is_demo=True,
    )
    db.add_all([freelancer, customer])
    db.flush()

    # ------------------------------------------------------------------
    # PROJECT 1: Roast & Crumb Cafe Web Portal (Mutually Approved, Active Execution,
    # Cross-Document Conflict, BriefDNA Graph, Shared Scope Simulator, DoneProof)
    # ------------------------------------------------------------------
    p1_src1_text = (
        "Hi! Build a responsive website for Roast & Crumb Cafe. Customers must browse our seasonal menu "
        "and submit a table reservation inquiry form. Budget is $3,200, target launch deadline July 20, 2026, "
        "and includes 2 rounds of revisions. Client will provide menu photos and pastry descriptions. "
        "Do NOT include online payment checkout or home delivery ordering."
    )
    p1_src2_text = (
        "Quick follow-up email: Please aim to launch by July 10, 2026 for our grand opening weekend, "
        "and confirm mobile menu responsiveness works cleanly."
    )
    proj1 = Project(
        owner_id=freelancer.id,
        title=f"Roast & Crumb Cafe Web Portal (Demo {tag.upper()})",
        category="website_development",
        customer_name=customer.full_name,
        customer_email=cu_email,
        status="active",
        readiness_score=88,
        readiness_breakdown={
            "confirmed_requirements": 85,
            "clarity_answers": 92,
            "evidence_grounding": 95,
            "open_risks": 80,
        },
        expected_delivery="July 20, 2026",
    )
    db.add(proj1)
    db.flush()
    db.add_all([
        ProjectMember(project_id=proj1.id, user_id=freelancer.id, role="freelancer"),
        ProjectMember(project_id=proj1.id, user_id=customer.id, role="customer"),
    ])

    src1 = SourceDocument(
        project_id=proj1.id,
        source_code="SRC-001",
        source_type="pasted_text",
        title="Initial Customer Request",
        content_text=p1_src1_text,
        extraction_status="ok",
        page_count=1,
        visibility="shared",
        uploaded_by_id=freelancer.id,
    )
    src2 = SourceDocument(
        project_id=proj1.id,
        source_code="SRC-002",
        source_type="email_note",
        title="Follow-up Grand Opening Email",
        content_text=p1_src2_text,
        extraction_status="ok",
        page_count=1,
        visibility="shared",
        uploaded_by_id=customer.id,
    )
    db.add_all([src1, src2])
    db.flush()

    r1 = _make_req(
        db, proj1.id, src1.id, "REQ-001",
        "Seasonal cafe menu display page",
        "Customers can browse the seasonal food and beverage menu with clear item details.",
        "functional", "deliverable", "confirmed",
        "browse our seasonal menu", p1_src1_text,
    )
    r2 = _make_req(
        db, proj1.id, src1.id, "REQ-002",
        "Table reservation inquiry form",
        "Customers can submit a table reservation inquiry with date, time, and party size.",
        "functional", "deliverable", "confirmed",
        "submit a table reservation inquiry form", p1_src1_text,
    )
    r3 = _make_req(
        db, proj1.id, src1.id, "REQ-003",
        "Responsive mobile and desktop layout",
        "Website adapts cleanly across mobile, tablet, and desktop viewports.",
        "non_functional", "non_functional", "confirmed",
        "responsive website", p1_src1_text,
    )
    r4 = _make_req(
        db, proj1.id, src1.id, "REQ-004",
        "Online payment checkout excluded",
        "Customer explicitly excluded Stripe, card checkout, and delivery ordering from Phase 1.",
        "constraints", "negative_constraint", "confirmed",
        "Do NOT include online payment checkout", p1_src1_text,
    )
    r5 = _make_req(
        db, proj1.id, src1.id, "REQ-005",
        "Launch deadline: July 20, 2026",
        "Customer initially stated target launch deadline July 20, 2026 (note follow-up July 10 request).",
        "timeline", "timeline", "confirmed",
        "target launch deadline July 20, 2026", p1_src1_text,
    )
    r6 = _make_req(
        db, proj1.id, src1.id, "REQ-006",
        "$3,200",
        "Stated Phase 1 budget of $3,200.",
        "budget", "budget", "confirmed",
        "Budget is $3,200", p1_src1_text,
    )
    r7 = _make_req(
        db, proj1.id, src1.id, "REQ-007",
        "Client provides menu photos and pastry descriptions",
        "Customer confirmed ownership of supplying photography and pastry copy.",
        "constraints", "responsibility", "confirmed",
        "Client will provide menu photos and pastry descriptions", p1_src1_text,
    )
    r8 = _make_req(
        db, proj1.id, src1.id, "REQ-008",
        "Table reservation seating capacity rules",
        "Exact max party size and notification email rules need final sign-off.",
        "functional", "functional", "unclear",
        "table reservation inquiry form", p1_src1_text,
        priority="medium",
        uncertainty_reason="Maximum party size and booking confirmation email recipient are unconfirmed.",
    )

    q1 = ClarificationQuestion(
        project_id=proj1.id,
        question_code="Q-001",
        decision_id="cafe_reservation_routing",
        question_text="Where should table reservation inquiry submissions be emailed?",
        simple_question_text="Which email address should receive table booking requests?",
        reason="Prevents missed customer table bookings at launch.",
        dimension="functional",
        priority="high",
        priority_justification="Blocks reservation inquiry notification testing.",
        affected_deliverables=["Table reservation inquiry form"],
        related_requirement_ids=[r2.id],
        generation_mode="rule_calibrated",
        status="answered",
        suggested_options=["bookings@roastandcrumb.com", "Owner personal email", "POS webhook only"],
    )
    q2 = ClarificationQuestion(
        project_id=proj1.id,
        question_code="Q-002",
        decision_id="cafe_party_size_limit",
        question_text="What is the maximum group size allowed on the online reservation form?",
        simple_question_text="How many guests can book online before calling the cafe directly?",
        reason="Clarifies form validation boundaries before UI QA.",
        dimension="functional",
        priority="medium",
        priority_justification="Direct acceptance rule for booking form validation.",
        affected_deliverables=["Table reservation inquiry form"],
        related_requirement_ids=[r2.id, r8.id],
        generation_mode="rule_calibrated",
        status="open",
        suggested_options=["Up to 6 guests", "Up to 10 guests", "Any size with notes field", "Not sure"],
    )
    db.add_all([q1, q2])
    db.flush()
    db.add(
        ClarificationAnswer(
            question_id=q1.id,
            project_id=proj1.id,
            answered_by_id=customer.id,
            answered_by_role="customer",
            answer_type="custom",
            answer_text="bookings@roastandcrumb.com",
        )
    )

    brief_out = GeneratedBriefOut(
        project_title="Roast & Crumb Cafe Web Portal",
        project_objective="Build a responsive cafe web portal with a seasonal menu showcase and table reservation inquiry form.",
        confirmed_scope=[
            BriefSectionItem(text="Seasonal cafe menu display page", provenance="customer_stated", source_quote="browse our seasonal menu"),
            BriefSectionItem(text="Table reservation inquiry form", provenance="customer_stated", source_quote="submit a table reservation inquiry form"),
            BriefSectionItem(text="Responsive mobile and desktop layout", provenance="customer_stated", source_quote="responsive website"),
        ],
        confirmed_functional_requirements=[
            BriefSectionItem(text="Seasonal Menu Showcase — Display seasonal food and drinks cleanly.", provenance="customer_stated", source_quote="browse our seasonal menu"),
            BriefSectionItem(text="Reservation Inquiry Form — Captures date, time, party size, and routes to bookings@roastandcrumb.com.", provenance="customer_stated", source_quote="submit a table reservation inquiry form"),
        ],
        confirmed_non_functional_requirements=[
            BriefSectionItem(text="Responsive Layout — Works cleanly on mobile, tablet, and desktop.", provenance="customer_stated", source_quote="responsive website"),
        ],
        deliverables_checklist=[
            BriefSectionItem(text="Seasonal cafe menu page", provenance="customer_stated", source_quote="browse our seasonal menu"),
            BriefSectionItem(text="Table reservation inquiry form", provenance="customer_stated", source_quote="submit a table reservation inquiry form"),
            BriefSectionItem(text="Responsive mobile & desktop build", provenance="customer_stated", source_quote="responsive website"),
        ],
        design_preferences="To be confirmed",
        constraints=[
            BriefSectionItem(text="Online payment checkout excluded: Phase 1 has no online payment or delivery checkout.", provenance="customer_stated", source_quote="Do NOT include online payment checkout"),
            BriefSectionItem(text="Revisions included: Up to 2 rounds of revisions.", provenance="customer_stated", source_quote="2 rounds of revisions"),
        ],
        responsibilities='Client provides menu photos and pastry descriptions (Source: "Client will provide menu photos and pastry descriptions")',
        deadline='Launch deadline July 20, 2026 (Source: "target launch deadline July 20, 2026")',
        budget="$3,200",
        acceptance_criteria="Menu renders clearly on mobile & desktop; reservation inquiry submits cleanly; no payment checkout scripts.",
        dependencies=["Final cafe photography & copy uploaded prior to staging build."],
        open_decisions=["Reconcile July 20 vs July 10 launch date in BriefDNA conflict panel", "Confirm max online party size (Q-002)"],
        clarification_questions=["[MEDIUM] How many guests can book online before calling the cafe directly?"],
    )
    brief_md = render_brief_markdown(brief_out)
    brief_json = brief_out.model_dump()
    bv1 = BriefVersion(
        project_id=proj1.id,
        version_number=1,
        label="Approved v1 (Baseline)",
        status="approved",
        content_json=brief_json,
        markdown_text=brief_md,
        content_hash=content_sha256(brief_md),
        source_references=[{"source_code": "SRC-001", "title": "Initial Customer Request"}],
        created_by_id=freelancer.id,
        created_by_label=freelancer.full_name,
    )
    db.add(bv1)
    db.flush()
    db.add_all([
        BriefApproval(brief_version_id=bv1.id, project_id=proj1.id, user_id=freelancer.id, user_role="freelancer", user_name=freelancer.full_name, note="Confirmed initial build scope."),
        BriefApproval(brief_version_id=bv1.id, project_id=proj1.id, user_id=customer.id, user_role="customer", user_name=customer.full_name, note="Agreed on seasonal menu & inquiry form."),
    ])

    ms1 = Milestone(project_id=proj1.id, title="Milestone 1 · Design & Menu Setup", description="Menu IA and responsive layout.", sequence_order=1, status="in_progress", target_date="2026-07-05")
    ms2 = Milestone(project_id=proj1.id, title="Milestone 2 · Reservation Form & Launch QA", description="Inquiry routing and responsiveness QA.", sequence_order=2, status="not_started", target_date="2026-07-20")
    db.add_all([ms1, ms2])
    db.flush()

    t1 = Task(project_id=proj1.id, milestone_id=ms1.id, requirement_id=r1.id, title="Build seasonal menu layout & category cards", description="Implement responsive menu page with seasonal specials.", status="completed", priority="high", estimated_effort="8 hours", planned_date="2026-07-02")
    t2 = Task(project_id=proj1.id, milestone_id=ms1.id, requirement_id=r3.id, title="Responsive navigation & mobile viewport styling", description="Ensure zero horizontal overflow across mobile and tablet breakpoints.", status="in_progress", priority="high", estimated_effort="10 hours", planned_date="2026-07-05")
    t3 = Task(project_id=proj1.id, milestone_id=ms2.id, requirement_id=r2.id, title="Build table reservation inquiry form & validation", description="Form validation + notification routing to bookings@roastandcrumb.com.", status="not_started", priority="high", estimated_effort="12 hours", planned_date="2026-07-12")
    t4 = Task(project_id=proj1.id, milestone_id=ms2.id, requirement_id=r4.id, title="Staging QA & exclusion guard check", description="Verify menu, booking form, and absence of payment scripts.", status="not_started", priority="medium", estimated_effort="6 hours", planned_date="2026-07-18")
    db.add_all([t1, t2, t3, t4])
    db.flush()
    db.add_all([
        TaskDependency(task_id=t2.id, depends_on_task_id=t1.id),
        TaskDependency(task_id=t3.id, depends_on_task_id=t2.id),
        TaskDependency(task_id=t4.id, depends_on_task_id=t3.id),
    ])

    # AlignAI paired submissions + Scope Mediator finding for Project 1
    ps1_fl = PerspectiveSubmission(
        project_id=proj1.id, user_id=freelancer.id, author_name=freelancer.full_name, role="freelancer",
        version_number=1, status="submitted",
        prompts_json=[{"id": "p_pay", "question": "Payment & Checkout Scope"}, {"id": "p_date", "question": "Launch Deadline"}],
        responses_json={"p_pay": "No online checkout in Phase 1; inquiry form only.", "p_date": "Delivering full build by July 20, 2026."},
        freeform_summary="Building seasonal menu + table inquiry form with July 20 target and zero online checkout.",
        submitted_at=datetime.now(timezone.utc),
    )
    ps1_cu = PerspectiveSubmission(
        project_id=proj1.id, user_id=customer.id, author_name=customer.full_name, role="customer",
        version_number=1, status="submitted",
        prompts_json=[{"id": "p_pay", "question": "Payment & Checkout Scope"}, {"id": "p_date", "question": "Launch Deadline"}],
        responses_json={"p_pay": "Inquiry form only, guests pay at the cafe counter.", "p_date": "Prefer July 10 soft launch if possible before July 20 opening."},
        freeform_summary="Menu + booking inquiry form only; hoping for July 10 soft preview ahead of July 20 launch.",
        submitted_at=datetime.now(timezone.utc),
    )
    db.add_all([ps1_fl, ps1_cu])
    db.flush()
    ar1 = AlignmentRun(
        project_id=proj1.id,
        customer_submission_id=ps1_cu.id,
        freelancer_submission_id=ps1_fl.id,
        customer_submission_version=1,
        freelancer_submission_version=1,
        correlation_id=f"demo-{tag}",
        alignment_score=84.0,
        score_formula="Weighted expectation match across scope, exclusions, and schedule.",
        score_breakdown={"aligned": 1, "conflicting": 1},
        critical_mismatches=["Launch target: July 10 vs July 20, 2026"],
        processing_mode="rule_calibrated",
        stage_modes={"alignment": "seeded_baseline"},
    )
    db.add(ar1)
    db.flush()
    db.add_all([
        AlignmentFinding(
            alignment_run_id=ar1.id, project_id=proj1.id, requirement_id=r4.id,
            topic_title="Offline In-Cafe Payment Boundary",
            customer_statement="Inquiry form only, guests pay at the cafe counter.",
            freelancer_statement="No online checkout in Phase 1; inquiry form only.",
            original_evidence_quote="Do NOT include online payment checkout",
            original_source_code="SRC-001",
            alignment_status="aligned",
            disagreement_category="aligned",
            exact_difference="Both parties agree guests pay in person and online checkout stays out of scope.",
            why_it_matters="Prevents unnecessary payment gateway scope creep.",
            impact_level="low",
        ),
        AlignmentFinding(
            alignment_run_id=ar1.id, project_id=proj1.id, requirement_id=r5.id,
            topic_title="Launch Date: July 10 Preview vs July 20 Baseline",
            customer_statement="Prefer July 10 soft launch if possible before July 20 opening.",
            freelancer_statement="Delivering full build by July 20, 2026.",
            original_evidence_quote="target launch deadline July 20, 2026",
            original_source_code="SRC-001",
            alignment_status="conflicting",
            disagreement_category="timeline_mismatch",
            exact_difference="Customer asked for July 10 preview in follow-up email while approved baseline specifies July 20.",
            why_it_matters="Compressing schedule by 10 days requires milestone adjustment or staged preview.",
            impact_level="high",
            neutral_options_json=[
                {"label": "Keep July 20 full launch, share July 12 staging preview", "type": "revised_wording"},
                {"label": "Keep approved July 20 target unchanged", "type": "customer_clarification"},
            ],
        ),
    ])

    db.add(
        ChangeRequest(
            project_id=proj1.id,
            baseline_brief_id=bv1.id,
            requested_by_id=customer.id,
            requested_by_name=customer.full_name,
            request_text="Can we add a pastry gallery Instagram feed widget on the homepage?",
            classification="new_requirement",
            impact_explanation="Adds third-party embed styling and staging QA review.",
            affected_deliverables=["Seasonal cafe menu page"],
            affected_tasks=[t1.id],
            affected_milestones=[ms1.id],
            decisions_required=["Confirm whether Instagram embed requires live API feed or curated static photos."],
            status="pending_review",
        )
    )
    db.commit()

    # Build genuine V9 BriefDNA Knowledge Graph + cross-doc conflict + DoneProof criteria + Scope Simulator!
    sync_project_graph(db, proj1.id)
    try:
        detect_cross_document_conflicts(db, proj1.id, src2)
    except Exception:
        pass
    generate_acceptance_criteria_from_brief(db, proj1)

    # Seed 1 genuine ScopeSimulator scenario using V9 deterministic CPM + Decimal engine
    hpd = Decimal("6.0")
    rate = Decimal("65.00")
    budget = Decimal("3200.00")
    snapshot, baseline_nodes = capture_project_snapshot(db, proj1, hours_per_day=hpd)
    baseline_fp, _ = compute_canonical_baseline_fingerprint(db, proj1, hours_per_day=hpd, working_days_per_week=5)
    sim_prompt = "Add loyalty stamp card signup widget (8 hours) dependent on responsive styling"
    ov_node = SimTaskNode(
        task_key="sim_loyalty_widget",
        title="Loyalty stamp card signup widget",
        effort_hours=Decimal("8.0"),
        duration_days=None,
        extra_cost=Decimal("120.00"),
        depends_on=[t2.id],
        change_tag="added",
    )
    base_calc = compute_cpm_schedule(baseline_nodes, hours_per_day=hpd, working_days_per_week=5, hourly_rate=rate)
    prop_calc = compute_cpm_schedule(baseline_nodes + [ov_node], hours_per_day=hpd, working_days_per_week=5, hourly_rate=rate)
    cmp_calc = compare_baseline_and_proposed(base_calc, prop_calc, baseline_budget=budget, proposed_customer_price=Decimal("640.00"))
    sim_obj = ScopeSimulation(
        project_id=proj1.id,
        created_by_id=freelancer.id,
        created_by_role="freelancer",
        title="What-If: Add Loyalty Stamp Card Widget",
        change_prompt=sim_prompt,
        baseline_brief_id=bv1.id,
        baseline_brief_hash=bv1.content_hash,
        baseline_fingerprint=baseline_fp,
        baseline_mode="approved_scope",
        scenario_revision=1,
        currency="USD",
        baseline_task_count=snapshot["baseline_task_count"],
        status="submitted_for_approval",
        hourly_rate_str="65.00",
        baseline_budget_str="3200.00",
        proposed_customer_price_str="640.00",
        hours_per_day_str="6.0",
        working_days_per_week=5,
        parsed_changes_json={"proposed_additions": [{"title": "Loyalty stamp card signup widget", "effort_hours": "8.0"}]},
        snapshot_json=snapshot,
        assumptions_json=["Schedule: 6.0 hours/day, 5 working days/week.", "Isolated scenario — approved baseline remains unchanged."],
        calculation_json=cmp_calc,
        impact_explanation="Deterministic CPM simulation adds 8.0 hours (+$520.00 estimated labor + $120.00 asset expense; quoted customer delta $640.00) alongside parallel booking tasks.",
        explanation_mode="deterministic_cpm",
    )
    db.add(sim_obj)
    db.flush()
    ov_obj = SimulationTaskOverride(
        simulation_id=sim_obj.id,
        operation="add",
        task_key="sim_loyalty_widget",
        title="Loyalty stamp card signup widget",
        effort_hours_str="8.0",
        extra_cost_str="120.00",
        depends_on_keys_json=[t2.id],
        notes="Seeded what-if scenario override",
    )
    db.add(ov_obj)
    _batch_index_embeddings(
        db,
        proj1.id,
        [
            ("source_chunk", src1.id, p1_src1_text, "shared"),
            ("source_chunk", src2.id, p1_src2_text, "shared"),
            ("requirement", r1.id, f"{r1.title}: {r1.description}", "shared"),
            ("requirement", r2.id, f"{r2.title}: {r2.description}", "shared"),
            ("requirement", r4.id, f"{r4.title}: {r4.description}", "shared"),
            ("requirement", r5.id, f"{r5.title}: {r5.description}", "shared"),
        ],
    )
    sim_obj.scenario_content_hash = compute_scenario_content_hash(
        baseline_fingerprint=baseline_fp,
        hourly_rate=sim_obj.hourly_rate_str,
        baseline_budget=sim_obj.baseline_budget_str,
        proposed_customer_price=sim_obj.proposed_customer_price_str,
        currency=sim_obj.currency,
        hours_per_day=sim_obj.hours_per_day_str,
        working_days_per_week=sim_obj.working_days_per_week,
        overrides_payload=[
            {
                "operation": ov_obj.operation,
                "target_task_id": ov_obj.target_task_id,
                "task_key": ov_obj.task_key,
                "title": ov_obj.title,
                "effort_hours": ov_obj.effort_hours_str,
                "duration_days": ov_obj.duration_days_str,
                "extra_cost": ov_obj.extra_cost_str,
                "depends_on_keys": ov_obj.depends_on_keys_json,
            }
        ],
    )
    db.commit()

    # ------------------------------------------------------------------
    # PROJECT 2: Summit Fitness Class & Trainer Portal (Awaiting Customer Clarification,
    # Draft Approval, and Customer's Independent Expectation Twin Submission)
    # ------------------------------------------------------------------
    p2_src_text = (
        "Need a gym and trainer booking portal for Summit Fitness. Members should view class schedules "
        "and book sessions with coaches. Budget is $4,800 with target launch August 15, 2026. "
        "Do NOT include live video streaming."
    )
    proj2 = Project(
        owner_id=freelancer.id,
        title=f"Summit Fitness Class Portal (Demo {tag.upper()})",
        category="website_development",
        customer_name=customer.full_name,
        customer_email=cu_email,
        status="under_review",
        readiness_score=64,
        readiness_breakdown={"confirmed_requirements": 70, "clarity_answers": 40, "evidence_grounding": 90, "open_risks": 56},
        expected_delivery="August 15, 2026",
    )
    db.add(proj2)
    db.flush()
    db.add_all([
        ProjectMember(project_id=proj2.id, user_id=freelancer.id, role="freelancer"),
        ProjectMember(project_id=proj2.id, user_id=customer.id, role="customer"),
    ])
    p2_src = SourceDocument(
        project_id=proj2.id,
        source_code="SRC-001",
        source_type="pasted_text",
        title="Initial Customer Request",
        content_text=p2_src_text,
        extraction_status="ok",
        page_count=1,
        visibility="shared",
        uploaded_by_id=freelancer.id,
    )
    db.add(p2_src)
    db.flush()
    p2_r1 = _make_req(db, proj2.id, p2_src.id, "REQ-001", "Class schedule directory", "Members browse weekly fitness class schedule.", "functional", "deliverable", "confirmed", "view class schedules", p2_src_text)
    p2_r2 = _make_req(db, proj2.id, p2_src.id, "REQ-002", "Trainer session booking", "Members book training slots with coaches.", "functional", "deliverable", "confirmed", "book sessions with coaches", p2_src_text)
    p2_r3 = _make_req(db, proj2.id, p2_src.id, "REQ-003", "Live video streaming excluded", "No live streaming functionality required in Phase 1.", "constraints", "negative_constraint", "confirmed", "Do NOT include live video streaming", p2_src_text)
    db.add(
        ClarificationQuestion(
            project_id=proj2.id,
            question_code="Q-001",
            decision_id="gym_trainer_manage",
            question_text="How will trainers update weekly class schedules and slot limits?",
            simple_question_text="How should staff manage class schedules and trainer availability?",
            reason="Determines whether a trainer admin view is required.",
            dimension="functional",
            priority="high",
            priority_justification="Key architectural scope choice before Brief approval.",
            affected_deliverables=["Class schedule directory"],
            related_requirement_ids=[p2_r1.id],
            generation_mode="rule_calibrated",
            status="open",
            suggested_options=["Simple staff admin dashboard", "Google Calendar sync", "Static schedule updated monthly", "Not sure"],
        )
    )
    p2_brief_out = GeneratedBriefOut(
        project_title="Summit Fitness Class Portal",
        project_objective="Deliver a fitness class schedule and trainer session booking portal.",
        confirmed_scope=[BriefSectionItem(text="Class schedule directory", provenance="customer_stated", source_quote="view class schedules")],
        confirmed_functional_requirements=[BriefSectionItem(text="Trainer session booking", provenance="customer_stated", source_quote="book sessions with coaches")],
        confirmed_non_functional_requirements=[],
        deliverables_checklist=[BriefSectionItem(text="Class schedule directory", provenance="customer_stated", source_quote="view class schedules"), BriefSectionItem(text="Trainer session booking", provenance="customer_stated", source_quote="book sessions with coaches")],
        design_preferences="To be confirmed",
        constraints=[BriefSectionItem(text="Live video streaming excluded", provenance="customer_stated", source_quote="Do NOT include live video streaming")],
        responsibilities="To be confirmed",
        deadline='August 15, 2026 (Source: "target launch August 15, 2026")',
        budget="$4,800",
        acceptance_criteria="To be confirmed",
        dependencies=["Clarify schedule management workflow before final approval."],
        open_decisions=["How staff manage class schedules (Q-001)"],
        clarification_questions=["[HIGH] How should staff manage class schedules and trainer availability?"],
    )
    p2_md = render_brief_markdown(p2_brief_out)
    p2_bv = BriefVersion(
        project_id=proj2.id,
        version_number=1,
        label="Draft v1 (Awaiting Customer Approval)",
        status="under_review",
        content_json=p2_brief_out.model_dump(),
        markdown_text=p2_md,
        content_hash=content_sha256(p2_md),
        source_references=[{"source_code": "SRC-001", "title": "Initial Customer Request"}],
        created_by_id=freelancer.id,
        created_by_label=freelancer.full_name,
    )
    db.add(p2_bv)
    db.flush()
    db.add(BriefApproval(brief_version_id=p2_bv.id, project_id=proj2.id, user_id=freelancer.id, user_role="freelancer", user_name=freelancer.full_name, note="Ready for customer review."))
    # Freelancer submits private Expectation Twin perspective on Project 2 so Customer can submit independently & unlock AlignAI!
    db.add(
        PerspectiveSubmission(
            project_id=proj2.id, user_id=freelancer.id, author_name=freelancer.full_name, role="freelancer",
            version_number=1, status="submitted",
            prompts_json=[{"id": "p_sched", "question": "Schedule Management"}, {"id": "p_stream", "question": "Streaming Scope"}],
            responses_json={"p_sched": "Simple staff admin table for coach time slots.", "p_stream": "In-studio sessions only; zero video streaming."},
            freeform_summary="Freelancer expectation: trainer schedule table + booking without streaming.",
            submitted_at=datetime.now(timezone.utc),
        )
    )
    _batch_index_embeddings(db, proj2.id, [("source_chunk", p2_src.id, p2_src_text, "shared"), ("requirement", p2_r1.id, p2_r1.title, "shared"), ("requirement", p2_r2.id, p2_r2.title, "shared"), ("requirement", p2_r3.id, p2_r3.title, "shared")])
    db.commit()
    sync_project_graph(db, proj2.id)

    active_user = freelancer if payload.role == "freelancer" else customer
    return _issue_demo_session_response(
        db,
        request,
        response,
        active_user,
        payload.role,
        proj1.id,
        proj2.id,
        proj1.id,
        tag,
        audit_action="demo_workspace_launched",
        do_login=payload.login,
    )


@router.post("/switch-role")
def switch_judge_demo_role(
    payload: DemoSwitchRoleRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Switch strictly between the paired Freelancer and Customer roles within the caller's own isolated demo workspace."""
    client_ip = get_client_ip(request)
    rate_limiter.check(f"demo_switch:{client_ip}", limit=40, window_seconds=60)
    target_user, p1_id, p2_id, active_p_id, tag = _resolve_existing_demo_workspace(
        db, current_user, payload.role, preferred_project_id=payload.project_id
    )
    return _issue_demo_session_response(
        db,
        request,
        response,
        target_user,
        payload.role,
        p1_id,
        p2_id,
        active_p_id,
        tag,
        audit_action="demo_role_switched",
        do_login=True,
    )
