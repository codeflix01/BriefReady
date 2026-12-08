"""AlignAI V5 Router — Expectation Twin, Alignment Matrix, Privacy-Safe Mediator, Idempotent Mutual Approval & Structured Sync.

V5 Hardening:
- Section 4 (Privacy): Shared mediation strictly retrieves ONLY `visibility == "shared"` memory so
  private freelancer notes can NEVER persist into shared `AlignmentFinding` records or leak to customers.
  Optional `private_only=True` freelancer mediation is never saved onto shared findings.
- Section 5 (Idempotency): `approve_resolution()` is strictly idempotent with transaction row-locking /
  atomic state checks — repeated approvals never duplicate briefs, text, notifications, or memory entries,
  and block rejected, superseded, stale, or concurrent conflicting approvals (`409 Conflict`).
- Section 6 (Stale Version Protection): Every AlignmentRun binds exact `(customer_submission_version,
  freelancer_submission_version)`; submitting a newer perspective marks prior runs `is_stale=True` and
  pending resolutions `superseded` while preserving complete historical audit trails.
- Section 7 (Structured Synchronization): Mutual approval synchronizes structured `Requirement` rows,
  `ClarificationQuestion` decision states, `DeliverablesChecklist`, `readiness_score`, `BriefVersion`
  JSON + Markdown (creating Revised Draft without mutating approved briefs), and relevant suggested `Task`s.
- Section 10 (Contextual Questions): Uses `generate_contextual_perspective_prompts(...)` with explicit
  `prompt_generation_mode` transparency.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.alignai_agent import (
    NO_ORIGINAL_EVIDENCE_MSG,
    compute_deterministic_alignment_score,
    generate_contextual_perspective_prompts,
    generate_dynamic_perspective_prompts,
    run_dual_perspective_alignment,
    run_scope_mediator,
)
from app.ai.retrieval.rag_engine import index_project_record
from app.database import get_db
from app.models.entities import (
    AlignmentFinding,
    AlignmentResolution,
    AlignmentRun,
    BriefVersion,
    ChangeRequest,
    ClarificationAnswer,
    ClarificationQuestion,
    Milestone,
    PerspectiveSubmission,
    Project,
    Requirement,
    SourceDocument,
    Task,
    User,
)
from app.security.auth import content_sha256, get_current_user, log_audit, require_project_membership
from app.services.project_service import event_bus, notify_project_members

router = APIRouter(prefix="/api", tags=["AlignAI (Expectation Twin & Scope Mediator)"])


class PerspectiveSubmitRequest(BaseModel):
    responses: dict[str, str] = Field(default_factory=dict)
    freeform_summary: str = Field(default="", max_length=16000)
    submit: bool = True
    allow_llm: bool = True


class AlignmentCompareRequest(BaseModel):
    allow_llm: bool = True


class ResolutionCreateRequest(BaseModel):
    resolution_type: Literal[
        "customer_clarification",
        "freelancer_clarification",
        "revised_wording",
        "explicit_exclusion",
        "deferred_decision",
        "new_scope_request",
    ] = "revised_wording"
    proposed_text: str = Field(min_length=3, max_length=4000)


class ResolutionApproveRequest(BaseModel):
    approve: bool = True


def _serialize_submission(sub: PerspectiveSubmission) -> dict[str, Any]:
    return {
        "id": sub.id,
        "project_id": sub.project_id,
        "user_id": sub.user_id,
        "author_name": sub.author_name,
        "role": sub.role,
        "version_number": sub.version_number,
        "status": sub.status,
        "prompts": sub.prompts_json,
        "responses": sub.responses_json,
        "freeform_summary": sub.freeform_summary,
        "submitted_at": sub.submitted_at.isoformat() if sub.submitted_at else None,
        "updated_at": sub.updated_at.isoformat() if sub.updated_at else None,
    }


def _serialize_resolution(r: AlignmentResolution) -> dict[str, Any]:
    return {
        "id": r.id,
        "finding_id": r.finding_id,
        "project_id": r.project_id,
        "requirement_id": r.requirement_id,
        "resolution_type": r.resolution_type,
        "proposed_text": r.proposed_text,
        "source_references": r.source_references,
        "proposed_by_role": r.proposed_by_role,
        "proposed_by_name": r.proposed_by_name,
        "customer_approved": r.customer_approved,
        "freelancer_approved": r.freelancer_approved,
        "approval_status": r.approval_status,
        "applied_at": r.applied_at.isoformat() if r.applied_at else None,
        "sync_summary": r.sync_summary_json or {},
        "resulting_brief_version_id": r.resulting_brief_version_id,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


def _serialize_finding(f: AlignmentFinding) -> dict[str, Any]:
    # Defense-in-depth: never serialize any mediation object not explicitly shared!
    med = f.mediation_evidence_json or {}
    if isinstance(med, dict) and med.get("visibility") == "freelancer_only":
        med = {}
    return {
        "id": f.id,
        "alignment_run_id": f.alignment_run_id,
        "project_id": f.project_id,
        "requirement_id": f.requirement_id,
        "topic_title": f.topic_title,
        "customer_statement": f.customer_statement,
        "freelancer_statement": f.freelancer_statement,
        "customer_evidence_span": f.customer_evidence_span_json or {},
        "freelancer_evidence_span": f.freelancer_evidence_span_json or {},
        "original_evidence_quote": f.original_evidence_quote or NO_ORIGINAL_EVIDENCE_MSG,
        "original_source_code": f.original_source_code,
        "original_evidence_meta": f.original_evidence_meta_json or {},
        "alignment_status": f.alignment_status,
        "disagreement_category": f.disagreement_category,
        "exact_difference": f.exact_difference,
        "why_it_matters": f.why_it_matters,
        "impact_level": f.impact_level,
        "neutral_options": f.neutral_options_json,
        "mediation_evidence": med,
        "resolutions": [_serialize_resolution(r) for r in f.resolutions],
        "updated_at": f.updated_at.isoformat() if f.updated_at else None,
    }


def _latest_role_sub(db: Session, project_id: str, role: str) -> Optional[PerspectiveSubmission]:
    return (
        db.query(PerspectiveSubmission)
        .filter(PerspectiveSubmission.project_id == project_id, PerspectiveSubmission.role == role)
        .order_by(PerspectiveSubmission.version_number.desc())
        .first()
    )


def _mark_prior_runs_stale(db: Session, project_id: str, reason: str, exclude_run_id: Optional[str] = None) -> int:
    """Section 6: Mark outdated alignment runs stale & supersede their pending resolutions while preserving history."""
    q = db.query(AlignmentRun).filter(AlignmentRun.project_id == project_id, AlignmentRun.is_stale == False)  # noqa: E712
    if exclude_run_id:
        q = q.filter(AlignmentRun.id != exclude_run_id)
    prior_runs = q.all()
    count = 0
    for old_run in prior_runs:
        old_run.is_stale = True
        old_run.stale_reason = reason[:240]
        count += 1
        # Supersede any pending resolutions attached to stale runs so they can NEVER silently mutate current scope
        for f in old_run.findings:
            for r in f.resolutions:
                if r.approval_status == "pending_counterpart_approval":
                    r.approval_status = "superseded"
    return count


def _recalculate_project_readiness(db: Session, project: Project) -> float:
    """Deterministically recalculate project readiness from structured Requirement & ClarificationQuestion rows."""
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    qs = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    confirmed = [r for r in reqs if r.status == "confirmed" and r.requirement_type != "negative_constraint" and r.verification_label != "Conflicting"]
    exclusions = [r for r in reqs if r.requirement_type == "negative_constraint"]
    unclear = [r for r in reqs if r.status == "unclear"]
    conflicting = [r for r in reqs if r.verification_label == "Conflicting"]
    answered_qs = [q for q in qs if q.status == "answered" or bool(q.answers)]
    open_qs = [q for q in qs if q.status == "open" and not q.answers]

    # Weighted readiness calculation consistent with readiness_agent dimensions
    core_score = min(100.0, len(confirmed) * 20.0) if confirmed else 10.0
    clarity_ratio = (len(answered_qs) / len(qs)) if qs else (1.0 if not unclear else 0.4)
    clarity_score = round(clarity_ratio * 100.0, 1)
    boundary_score = 90.0 if (exclusions or len(confirmed) >= 2) else 50.0
    conflict_penalty = min(40.0, len(conflicting) * 20.0)
    unclear_penalty = min(25.0, len(unclear) * 6.0)

    total = round(max(5.0, min(100.0, (0.45 * core_score + 0.35 * clarity_score + 0.20 * boundary_score) - conflict_penalty - unclear_penalty)), 1)
    project.readiness_score = total
    project.readiness_breakdown = {
        "overall_score": total,
        "confirmed_count": len(confirmed),
        "exclusions_count": len(exclusions),
        "unclear_count": len(unclear),
        "conflicting_count": len(conflicting),
        "answered_clarifications": len(answered_qs),
        "open_clarifications": len(open_qs),
        "updated_via": "alignai_structured_sync",
    }
    return total


def _synchronize_structured_records_on_mutual_approval(
    db: Session,
    project: Project,
    finding: AlignmentFinding,
    res: AlignmentResolution,
    current_user: User,
    now: datetime,
) -> dict[str, Any]:
    """Section 7: Synchronize structured Requirement, ClarificationQuestion, Deliverables, Readiness, Brief JSON+Markdown & Tasks."""
    sync_summary: dict[str, Any] = {
        "requirement_action": "none",
        "requirement_id": res.requirement_id or finding.requirement_id,
        "clarifications_resolved": 0,
        "brief_action": "none",
        "brief_version_id": None,
        "change_request_id": None,
        "tasks_updated": [],
        "updated_readiness_score": None,
    }

    # 1. Update or create structured Requirement row
    target_req: Optional[Requirement] = None
    if res.requirement_id or finding.requirement_id:
        target_req = db.query(Requirement).filter(
            Requirement.id == (res.requirement_id or finding.requirement_id),
            Requirement.project_id == project.id,
        ).first()

    existing_reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    next_req_num = len(existing_reqs) + 1

    if res.resolution_type == "explicit_exclusion":
        if target_req:
            target_req.requirement_type = "negative_constraint"
            target_req.category = "constraints"
            target_req.status = "confirmed"
            target_req.verification_label = "Evidence verified"
            target_req.requires_human_review = False
            target_req.description = f"Mutually excluded via AlignAI: {res.proposed_text}"
            sync_summary["requirement_action"] = "converted_to_negative_constraint"
            sync_summary["requirement_id"] = target_req.id
        else:
            new_req = Requirement(
                project_id=project.id,
                req_code=f"REQ-{next_req_num:03d}",
                title=f"Excluded: {finding.topic_title[:160]}",
                description=f"Mutually agreed exclusion (AlignAI): {res.proposed_text}",
                category="constraints",
                requirement_type="negative_constraint",
                status="confirmed",
                priority="high",
                priority_source="customer_confirmed",
                priority_justification="Mutually agreed scope exclusion via AlignAI resolution.",
                verification_label="Evidence verified",
                requires_human_review=False,
                provenance="mutually_agreed",
            )
            db.add(new_req)
            db.flush()
            res.requirement_id = new_req.id
            sync_summary["requirement_action"] = "created_negative_constraint"
            sync_summary["requirement_id"] = new_req.id
    elif res.resolution_type == "deferred_decision":
        if target_req:
            target_req.status = "unclear"
            target_req.priority = "low"
            target_req.verification_label = "Deferred (Phase 2)"
            target_req.uncertainty_reason = f"Deferred via AlignAI mutual resolution: {res.proposed_text}"
            sync_summary["requirement_action"] = "marked_deferred"
            sync_summary["requirement_id"] = target_req.id
        else:
            new_req = Requirement(
                project_id=project.id,
                req_code=f"REQ-{next_req_num:03d}",
                title=f"Deferred: {finding.topic_title[:160]}",
                description=f"Mutually deferred via AlignAI: {res.proposed_text}",
                category="functional",
                requirement_type="functional",
                status="unclear",
                priority="low",
                priority_source="customer_confirmed",
                priority_justification="Mutually deferred to a future phase via AlignAI resolution.",
                verification_label="Deferred (Phase 2)",
                uncertainty_reason=f"Deferred via AlignAI: {res.proposed_text}",
                requires_human_review=False,
                provenance="mutually_agreed",
            )
            db.add(new_req)
            db.flush()
            res.requirement_id = new_req.id
            sync_summary["requirement_action"] = "created_deferred_requirement"
            sync_summary["requirement_id"] = new_req.id
    else:
        # revised_wording | customer_clarification | freelancer_clarification | new_scope_request
        if target_req:
            target_req.status = "confirmed"
            target_req.verification_label = "Evidence verified"
            target_req.requires_human_review = False
            target_req.description = f"{target_req.description}\n[AlignAI Mutually Agreed]: {res.proposed_text}".strip()
            target_req.uncertainty_reason = None
            sync_summary["requirement_action"] = "updated_confirmed_requirement"
            sync_summary["requirement_id"] = target_req.id
        else:
            new_req = Requirement(
                project_id=project.id,
                req_code=f"REQ-{next_req_num:03d}",
                title=finding.topic_title[:180],
                description=f"Mutually agreed via AlignAI ({res.resolution_type.replace('_', ' ')}): {res.proposed_text}",
                category="deliverables" if res.resolution_type == "new_scope_request" else "functional",
                requirement_type="deliverable" if res.resolution_type == "new_scope_request" else "functional",
                status="confirmed",
                priority="high",
                priority_source="customer_confirmed",
                priority_justification="Confirmed by both Customer and Freelancer via AlignAI mutual approval.",
                verification_label="Evidence verified",
                requires_human_review=False,
                provenance="mutually_agreed",
            )
            db.add(new_req)
            db.flush()
            res.requirement_id = new_req.id
            sync_summary["requirement_action"] = "created_confirmed_requirement"
            sync_summary["requirement_id"] = new_req.id

    # 2. Resolve related open ClarificationQuestions
    topic_tokens = {t for t in re.findall(r"[a-z0-9]+", finding.topic_title.lower()) if len(t) >= 4}
    open_qs = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    for q in open_qs:
        if q.status != "open":
            continue
        q_tokens = {t for t in re.findall(r"[a-z0-9]+", f"{q.question_text} {q.reason}".lower()) if len(t) >= 4}
        if topic_tokens and len(topic_tokens & q_tokens) >= 1:
            q.status = "not_applicable" if res.resolution_type == "explicit_exclusion" else "answered"
            ans_row = ClarificationAnswer(
                question_id=q.id,
                project_id=project.id,
                answered_by_id=current_user.id,
                answered_by_role="mutual_alignai",
                answer_type="not_applicable" if res.resolution_type == "explicit_exclusion" else "custom",
                answer_text=f"[AlignAI Mutually Agreed]: {res.proposed_text}",
            )
            db.add(ans_row)
            sync_summary["clarifications_resolved"] += 1

    db.flush()

    # 3. Rebuild structured deliverables / exclusions / brief JSON + Markdown consistently
    all_reqs = db.query(Requirement).filter(Requirement.project_id == project.id).order_by(Requirement.created_at.asc()).all()
    deliverables_checklist = [
        {
            "req_code": r.req_code,
            "text": r.title,
            "description": r.description,
            "provenance": r.provenance,
            "verification_label": r.verification_label,
        }
        for r in all_reqs
        if r.status == "confirmed" and r.requirement_type != "negative_constraint" and r.verification_label != "Conflicting"
    ]
    exclusions_list = [
        {"req_code": r.req_code, "text": r.title, "description": r.description}
        for r in all_reqs
        if r.requirement_type == "negative_constraint"
    ]
    unclear_list = [
        {"req_code": r.req_code, "text": r.title, "reason": r.uncertainty_reason or "Needs clarification"}
        for r in all_reqs
        if r.status == "unclear"
    ]

    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    resolution_block = (
        f"\n\n## AlignAI Mutually Approved Resolution — {finding.topic_title}\n"
        f"- **Resolution ID:** `{res.id}`\n"
        f"- **Type:** {res.resolution_type.replace('_', ' ')}\n"
        f"- **Agreed Decision:** {res.proposed_text}\n"
        f"- **Approved By:** Customer & Freelancer\n"
    )
    if latest_brief is not None:
        base_json = dict(latest_brief.content_json or {})
        base_json["deliverables_checklist"] = deliverables_checklist
        base_json["exclusions"] = exclusions_list
        base_json["unclear_items"] = unclear_list
        approved_res_list = list(base_json.get("alignai_resolutions") or [])
        approved_res_list.append({
            "resolution_id": res.id,
            "topic_title": finding.topic_title,
            "resolution_type": res.resolution_type,
            "agreed_decision": res.proposed_text,
            "approved_at": now.isoformat(),
        })
        base_json["alignai_resolutions"] = approved_res_list

        if latest_brief.status == "draft":
            new_md = latest_brief.markdown_text + resolution_block
            latest_brief.markdown_text = new_md
            latest_brief.content_hash = content_sha256(new_md)
            base_json["markdown"] = new_md
            latest_brief.content_json = base_json
            res.resulting_brief_version_id = latest_brief.id
            sync_summary["brief_action"] = "updated_draft_brief_and_json"
            sync_summary["brief_version_id"] = latest_brief.id
        else:
            # IMMUTABLE APPROVED BRIEF PRESERVED -> create new Revised Draft v(N+1)!
            next_ver = latest_brief.version_number + 1
            new_md = latest_brief.markdown_text + resolution_block
            base_json["markdown"] = new_md
            new_bv = BriefVersion(
                project_id=project.id,
                version_number=next_ver,
                label=f"Revised Draft v{next_ver} (AlignAI Resolution)",
                status="draft",
                content_json=base_json,
                markdown_text=new_md,
                content_hash=content_sha256(new_md),
                source_references=latest_brief.source_references,
                created_by_id=current_user.id,
                created_by_label=f"{current_user.full_name} (AlignAI)",
            )
            db.add(new_bv)
            db.flush()
            res.resulting_brief_version_id = new_bv.id
            sync_summary["brief_action"] = "created_revised_draft_preserving_approved_brief"
            sync_summary["brief_version_id"] = new_bv.id

            # If modifying approved scope, record a linked ChangeRequest for full governance traceability!
            if res.resolution_type in {"new_scope_request", "revised_wording", "explicit_exclusion"}:
                cr = ChangeRequest(
                    project_id=project.id,
                    baseline_brief_id=latest_brief.id,
                    requested_by_id=res.proposed_by_id,
                    requested_by_name=res.proposed_by_name,
                    request_text=f"[AlignAI Resolution — {finding.topic_title}] {res.proposed_text}",
                    classification=(
                        "removed_requirement" if res.resolution_type == "explicit_exclusion"
                        else ("new_requirement" if res.resolution_type == "new_scope_request" else "modified_requirement")
                    ),
                    impact_explanation=f"Mutually agreed via AlignAI Scope Mediator; generated Revised Draft v{next_ver} while preserving {latest_brief.label} immutable.",
                    affected_deliverables=[finding.topic_title],
                    status="accepted",
                    reviewer_note="Mutually approved via AlignAI.",
                    reviewed_by_id=current_user.id,
                    reviewed_at=now,
                    resulting_brief_version_id=new_bv.id,
                )
                db.add(cr)
                db.flush()
                sync_summary["change_request_id"] = cr.id

    # 4. Synchronize relevant suggested execution tasks (if plan exists)
    milestones = db.query(Milestone).filter(Milestone.project_id == project.id).order_by(Milestone.sequence_order.desc()).all()
    tasks = db.query(Task).filter(Task.project_id == project.id).all()
    if tasks:
        if res.resolution_type == "explicit_exclusion" and topic_tokens:
            for t in tasks:
                t_toks = {w for w in re.findall(r"[a-z0-9]+", f"{t.title} {t.description}".lower()) if len(w) >= 4}
                if len(topic_tokens & t_toks) >= 1 and t.status != "completed":
                    t.is_applicable = False
                    t.status = "blocked"
                    t.description = f"[Excluded via AlignAI]: {res.proposed_text} | Original: {t.description}"
                    sync_summary["tasks_updated"].append({"task_id": t.id, "action": "marked_excluded_not_applicable"})
        elif res.resolution_type in {"new_scope_request", "revised_wording"} and milestones:
            # Avoid adding duplicate task if one already matches this resolution
            if not any(res.id[:8] in (t.description or "") for t in tasks):
                new_task = Task(
                    project_id=project.id,
                    milestone_id=milestones[0].id,
                    requirement_id=res.requirement_id,
                    title=f"Implement agreed scope: {finding.topic_title[:120]}",
                    description=f"AlignAI resolution ({res.id[:8]}): {res.proposed_text}",
                    status="not_started",
                    priority="medium",
                    weight=1.0,
                    is_ai_suggested=True,
                    customer_visible=True,
                    estimated_effort="Effort estimation required (freelancer review)",
                )
                db.add(new_task)
                db.flush()
                sync_summary["tasks_updated"].append({"task_id": new_task.id, "action": "added_suggested_task"})

    # 5. Recalculate project readiness score deterministically
    sync_summary["updated_readiness_score"] = _recalculate_project_readiness(db, project)
    return sync_summary


async def _execute_and_persist_comparison(
    db: Session,
    project: Project,
    cust_sub: PerspectiveSubmission,
    free_sub: PerspectiveSubmission,
    allow_llm: bool = True,
) -> AlignmentRun:
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    sources = (
        db.query(SourceDocument)
        .filter(SourceDocument.project_id == project.id, SourceDocument.visibility == "shared")
        .order_by(SourceDocument.created_at.asc())
        .all()
    )

    comp = await run_dual_perspective_alignment(
        project=project,
        customer_sub=cust_sub,
        freelancer_sub=free_sub,
        requirements=reqs,
        sources=sources,
        allow_llm=allow_llm,
    )

    # Mark all older alignment runs stale before inserting the new current run (preserving full history!)
    _mark_prior_runs_stale(
        db,
        project.id,
        reason=f"Superseded by fresh comparison for Customer v{cust_sub.version_number} vs. Freelancer v{free_sub.version_number}.",
    )

    run = AlignmentRun(
        project_id=project.id,
        customer_submission_id=cust_sub.id,
        freelancer_submission_id=free_sub.id,
        customer_submission_version=cust_sub.version_number,
        freelancer_submission_version=free_sub.version_number,
        is_stale=False,
        stale_reason=None,
        correlation_id=comp["correlation_id"],
        alignment_score=comp["alignment_score"],
        score_formula=comp["score_formula"],
        score_breakdown=comp["score_breakdown"],
        critical_mismatches=comp["critical_mismatches"],
        processing_mode=comp["processing_mode"],
        stage_modes=comp["stage_modes"],
    )
    db.add(run)
    db.flush()

    for f_data in comp["findings"]:
        finding = AlignmentFinding(
            alignment_run_id=run.id,
            project_id=project.id,
            requirement_id=f_data.get("requirement_id"),
            topic_title=f_data["topic_title"],
            customer_statement=f_data.get("customer_statement"),
            freelancer_statement=f_data.get("freelancer_statement"),
            customer_evidence_span_json=f_data.get("customer_evidence_span") or {},
            freelancer_evidence_span_json=f_data.get("freelancer_evidence_span") or {},
            original_evidence_quote=f_data.get("original_evidence_quote") or NO_ORIGINAL_EVIDENCE_MSG,
            original_source_code=f_data.get("original_source_code"),
            original_evidence_meta_json=f_data.get("original_evidence_meta") or {},
            alignment_status=f_data["alignment_status"],
            disagreement_category=f_data["disagreement_category"],
            exact_difference=f_data["exact_difference"],
            why_it_matters=f_data["why_it_matters"],
            impact_level=f_data["impact_level"],
            neutral_options_json=f_data.get("neutral_options", []),
        )
        db.add(finding)
        db.flush()
        index_project_record(
            db,
            project.id,
            "alignment_finding",
            finding.id,
            f"AlignAI [{finding.alignment_status.upper()}] {finding.topic_title}: {finding.exact_difference}",
            visibility="shared",
        )

    db.commit()
    db.refresh(run)
    event_bus.publish(
        project.id,
        "alignai_updated",
        {"alignment_run_id": run.id, "alignment_score": run.alignment_score},
    )
    return run


@router.get("/projects/{project_id}/alignai")
async def get_alignai_state(
    project_id: str,
    allow_llm_prompts: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return AlignAI Expectation Twin & Scope Mediator state with strict independent submission privacy."""
    project, member = require_project_membership(db, project_id, current_user)
    my_role = member.role
    other_role = "customer" if my_role == "freelancer" else "freelancer"

    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    clars = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    prompts, prompt_mode = await generate_contextual_perspective_prompts(
        project, reqs, role=my_role, clarifications=clars, allow_llm=allow_llm_prompts
    )

    my_sub = _latest_role_sub(db, project.id, my_role)
    other_sub = _latest_role_sub(db, project.id, other_role)

    both_submitted = bool(
        my_sub and my_sub.status == "submitted" and other_sub and other_sub.status == "submitted"
    )

    all_runs = (
        db.query(AlignmentRun)
        .filter(AlignmentRun.project_id == project.id)
        .order_by(AlignmentRun.created_at.desc())
        .all()
    )
    latest_run = all_runs[0] if all_runs else None

    # Verify version match so a stale run is ALWAYS surfaced accurately as stale!
    if latest_run and both_submitted:
        cust_sub = my_sub if my_role == "customer" else other_sub
        free_sub = my_sub if my_role == "freelancer" else other_sub
        if (
            cust_sub
            and free_sub
            and (
                latest_run.customer_submission_version != cust_sub.version_number
                or latest_run.freelancer_submission_version != free_sub.version_number
            )
            and not latest_run.is_stale
        ):
            latest_run.is_stale = True
            latest_run.stale_reason = "Newer participant perspective version submitted; recomputation required."
            db.commit()

    other_sub_payload: Optional[dict[str, Any]] = None
    if other_sub:
        if both_submitted:
            other_sub_payload = _serialize_submission(other_sub)
        else:
            other_sub_payload = {
                "id": other_sub.id,
                "role": other_sub.role,
                "status": other_sub.status,
                "version_number": other_sub.version_number,
                "submitted_at": other_sub.submitted_at.isoformat() if other_sub.submitted_at else None,
                "privacy_locked": True,
                "privacy_notice": (
                    f"The {other_role} has {'submitted' if other_sub.status == 'submitted' else 'started'} their independent understanding. "
                    "It unlocks automatically once both Customer and Freelancer have submitted."
                ),
            }

    run_payload = None
    if latest_run and both_submitted:
        run_payload = {
            "id": latest_run.id,
            "correlation_id": latest_run.correlation_id,
            "customer_submission_version": latest_run.customer_submission_version,
            "freelancer_submission_version": latest_run.freelancer_submission_version,
            "is_stale": latest_run.is_stale,
            "stale_reason": latest_run.stale_reason,
            "alignment_score": latest_run.alignment_score,
            "score_formula": latest_run.score_formula,
            "score_breakdown": latest_run.score_breakdown,
            "critical_mismatches": latest_run.critical_mismatches,
            "processing_mode": latest_run.processing_mode,
            "stage_modes": latest_run.stage_modes,
            "created_at": latest_run.created_at.isoformat(),
            "findings": [_serialize_finding(f) for f in latest_run.findings],
        }

    return {
        "project_id": project.id,
        "my_role": my_role,
        "dynamic_prompts": prompts,
        "prompt_generation_mode": prompt_mode,
        "my_submission": _serialize_submission(my_sub) if my_sub else None,
        "counterpart_submission": other_sub_payload,
        "both_submitted": both_submitted,
        "latest_alignment_run": run_payload,
        "historical_runs_count": max(0, len(all_runs) - 1),
    }


@router.post("/projects/{project_id}/alignai/perspective", status_code=status.HTTP_201_CREATED)
async def submit_perspective(
    project_id: str,
    payload: PerspectiveSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Save draft or submit an independent Customer or Freelancer understanding (marks prior runs stale!)."""
    project, member = require_project_membership(db, project_id, current_user)
    role = member.role

    non_empty_answers = {k: v.strip() for k, v in payload.responses.items() if str(v or "").strip()}
    if payload.submit and not non_empty_answers and not payload.freeform_summary.strip():
        raise HTTPException(
            status_code=400,
            detail="Please provide your project understanding before submitting.",
        )

    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    clars = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    prompts = generate_dynamic_perspective_prompts(project, reqs, role=role, clarifications=clars)
    prev = _latest_role_sub(db, project.id, role)
    next_ver = (prev.version_number + 1) if (prev and prev.status == "submitted") else (prev.version_number if prev else 1)

    if prev and prev.status == "draft":
        sub = prev
        sub.responses_json = non_empty_answers
        sub.freeform_summary = payload.freeform_summary.strip()
        sub.prompts_json = prompts
        sub.status = "submitted" if payload.submit else "draft"
        if payload.submit:
            sub.submitted_at = datetime.now(timezone.utc)
    else:
        sub = PerspectiveSubmission(
            project_id=project.id,
            user_id=current_user.id,
            author_name=current_user.full_name,
            role=role,
            version_number=next_ver,
            status="submitted" if payload.submit else "draft",
            prompts_json=prompts,
            responses_json=non_empty_answers,
            freeform_summary=payload.freeform_summary.strip(),
            submitted_at=datetime.now(timezone.utc) if payload.submit else None,
        )
        db.add(sub)

    db.flush()

    # Section 6: Immediately invalidate prior alignment runs when a newer perspective version is submitted!
    if payload.submit:
        _mark_prior_runs_stale(
            db,
            project.id,
            reason=f"{role.capitalize()} submitted newer perspective v{sub.version_number}.",
        )

    log_audit(
        db,
        "alignai_perspective_submitted" if payload.submit else "alignai_perspective_draft_saved",
        "perspective_submission",
        sub.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"role": role, "version": sub.version_number},
    )

    if payload.submit:
        notify_project_members(
            db,
            project.id,
            exclude_user_id=current_user.id,
            kind="alignai_submitted",
            title=f"AlignAI perspective submitted on {project.title}",
            message=f"{current_user.full_name} ({role}) submitted independent project understanding v{sub.version_number}.",
        )

    db.commit()
    db.refresh(sub)

    cust_sub = _latest_role_sub(db, project.id, "customer")
    free_sub = _latest_role_sub(db, project.id, "freelancer")
    alignment_run = None
    if (
        payload.submit
        and cust_sub
        and cust_sub.status == "submitted"
        and free_sub
        and free_sub.status == "submitted"
    ):
        for s_obj in (cust_sub, free_sub):
            combined = " ".join(s_obj.responses_json.values()) + " " + s_obj.freeform_summary
            index_project_record(
                db,
                project.id,
                "perspective",
                s_obj.id,
                f"AlignAI {s_obj.role.upper()} Perspective v{s_obj.version_number}: {combined}",
                visibility="shared",
            )
        db.commit()
        alignment_run = await _execute_and_persist_comparison(
            db, project, cust_sub, free_sub, allow_llm=payload.allow_llm
        )

    return {
        "submission": _serialize_submission(sub),
        "both_submitted": alignment_run is not None,
        "alignment_run_id": alignment_run.id if alignment_run else None,
        "alignment_score": alignment_run.alignment_score if alignment_run else None,
    }


@router.post("/projects/{project_id}/alignai/compare")
async def trigger_alignment_comparison(
    project_id: str,
    payload: AlignmentCompareRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    cust_sub = _latest_role_sub(db, project.id, "customer")
    free_sub = _latest_role_sub(db, project.id, "freelancer")
    if not (cust_sub and cust_sub.status == "submitted" and free_sub and free_sub.status == "submitted"):
        raise HTTPException(
            status_code=400,
            detail="Both Customer and Freelancer must independently submit their understanding before running AlignAI comparison.",
        )
    run = await _execute_and_persist_comparison(db, project, cust_sub, free_sub, allow_llm=payload.allow_llm)
    return {
        "id": run.id,
        "correlation_id": run.correlation_id,
        "customer_submission_version": run.customer_submission_version,
        "freelancer_submission_version": run.freelancer_submission_version,
        "is_stale": run.is_stale,
        "alignment_score": run.alignment_score,
        "score_formula": run.score_formula,
        "score_breakdown": run.score_breakdown,
        "critical_mismatches": run.critical_mismatches,
        "processing_mode": run.processing_mode,
        "stage_modes": run.stage_modes,
        "findings": [_serialize_finding(f) for f in run.findings],
    }


@router.post("/projects/{project_id}/alignai/findings/{finding_id}/mediate")
async def mediate_finding(
    project_id: str,
    finding_id: str,
    allow_llm: bool = True,
    private_only: bool = False,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run Neutral AI Scope Mediator with STRICT Privacy Isolation (Section 4).

    - Default (`private_only=False`): Shared mediation using ONLY `visibility == "shared"` evidence,
      safely persisted onto the shared `AlignmentFinding`.
    - Optional (`private_only=True`, freelancer-only): Uses freelancer-private context and is NEVER
      persisted onto the shared `AlignmentFinding` so it can never leak to the customer!
    """
    project, member = require_project_membership(db, project_id, current_user)
    if private_only and member.role != "freelancer":
        raise HTTPException(status_code=403, detail="Private freelancer mediation is restricted to the project freelancer.")

    finding = (
        db.query(AlignmentFinding)
        .filter(AlignmentFinding.id == finding_id, AlignmentFinding.project_id == project.id)
        .first()
    )
    if not finding:
        raise HTTPException(status_code=404, detail="Alignment finding not found.")

    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    briefs = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .all()
    )
    changes = db.query(ChangeRequest).filter(ChangeRequest.project_id == project.id).all()

    vis_scope: Literal["shared", "freelancer_only"] = "freelancer_only" if (private_only and member.role == "freelancer") else "shared"
    mediation = await run_scope_mediator(
        db=db,
        project=project,
        finding=finding,
        viewer_role=member.role,
        requirements=reqs,
        briefs=briefs,
        changes=changes,
        allow_llm=allow_llm,
        visibility_scope=vis_scope,
    )

    # CRITICAL SECTION 4 INVARIANT: Persist ONLY shared mediation onto shared AlignmentFinding!
    if vis_scope == "shared":
        finding.mediation_evidence_json = mediation
        db.commit()
    return mediation


@router.post("/projects/{project_id}/alignai/findings/{finding_id}/resolutions", status_code=status.HTTP_201_CREATED)
def propose_resolution(
    project_id: str,
    finding_id: str,
    payload: ResolutionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Propose a concrete resolution for an expectation mismatch (blocked on stale runs or already-resolved findings)."""
    project, member = require_project_membership(db, project_id, current_user)
    finding = (
        db.query(AlignmentFinding)
        .filter(AlignmentFinding.id == finding_id, AlignmentFinding.project_id == project.id)
        .first()
    )
    if not finding:
        raise HTTPException(status_code=404, detail="Alignment finding not found.")

    run = db.query(AlignmentRun).filter(AlignmentRun.id == finding.alignment_run_id).first()
    if run and run.is_stale:
        raise HTTPException(
            status_code=409,
            detail="This alignment run is stale because a newer perspective version was submitted. Please review the latest alignment comparison.",
        )
    if finding.alignment_status == "resolved":
        raise HTTPException(
            status_code=409,
            detail="This finding has already been mutually resolved.",
        )

    now = datetime.now(timezone.utc)
    is_cust = member.role == "customer"

    res = AlignmentResolution(
        finding_id=finding.id,
        project_id=project.id,
        requirement_id=finding.requirement_id,
        customer_submission_id=run.customer_submission_id if run else None,
        freelancer_submission_id=run.freelancer_submission_id if run else None,
        resolution_type=payload.resolution_type,
        proposed_text=payload.proposed_text.strip(),
        source_references=[finding.original_source_code] if finding.original_source_code else [],
        proposed_by_id=current_user.id,
        proposed_by_role=member.role,
        proposed_by_name=current_user.full_name,
        customer_approved=is_cust,
        freelancer_approved=not is_cust,
        customer_approved_at=now if is_cust else None,
        freelancer_approved_at=now if not is_cust else None,
        approval_status="pending_counterpart_approval",
    )
    db.add(res)
    db.flush()

    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="alignai_resolution_proposed",
        title=f"Resolution proposed on {project.title}",
        message=f"{current_user.full_name} proposed a resolution for '{finding.topic_title}'. Review & approve in AlignAI.",
    )
    log_audit(db, "alignai_resolution_proposed", "alignment_resolution", res.id, project_id=project.id, user_id=current_user.id)
    db.commit()
    db.refresh(res)
    event_bus.publish(project.id, "alignai_resolution_proposed", {"finding_id": finding.id, "resolution_id": res.id})
    return _serialize_resolution(res)


@router.post("/projects/{project_id}/alignai/resolutions/{resolution_id}/approve")
def approve_resolution(
    project_id: str,
    resolution_id: str,
    payload: ResolutionApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Idempotent, stale-protected mutual approval with full structured requirement & brief synchronization (Sections 5, 6, 7)."""
    project, member = require_project_membership(db, project_id, current_user)

    # Row-level lock on PostgreSQL (gracefully ignored on SQLite which serializes write transactions)
    q = db.query(AlignmentResolution).filter(
        AlignmentResolution.id == resolution_id,
        AlignmentResolution.project_id == project.id,
    )
    try:
        if db.bind and db.bind.dialect.name != "sqlite":
            q = q.with_for_update()
    except Exception:
        pass
    res = q.first()
    if not res:
        raise HTTPException(status_code=404, detail="Resolution not found.")

    finding = db.query(AlignmentFinding).filter(AlignmentFinding.id == res.finding_id).first()
    if not finding:
        raise HTTPException(status_code=404, detail="Parent alignment finding not found.")
    run = db.query(AlignmentRun).filter(AlignmentRun.id == finding.alignment_run_id).first()

    # SECTION 5 IDEMPOTENCY: If already mutually approved & applied, return safe consistent response with ZERO DB mutation!
    if res.approval_status == "mutually_approved" and res.applied_at is not None:
        if not payload.approve:
            raise HTTPException(status_code=409, detail="Cannot reject a resolution that has already been mutually approved and applied.")
        return {
            "resolution": _serialize_resolution(res),
            "finding_status": finding.alignment_status,
            "mutually_approved": True,
            "already_applied": True,
            "idempotent_replay": True,
            "new_alignment_score": run.alignment_score if run else None,
            "sync_summary": res.sync_summary_json or {},
        }

    # Block approving/modifying rejected or superseded resolutions
    if res.approval_status in {"rejected", "superseded"}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot modify resolution because its status is '{res.approval_status}'.",
        )

    # SECTION 6 STALE CHECK: Prevent obsolete resolutions on stale runs from modifying current scope!
    if run:
        cust_sub = _latest_role_sub(db, project.id, "customer")
        free_sub = _latest_role_sub(db, project.id, "freelancer")
        version_mismatch = bool(
            (cust_sub and cust_sub.status == "submitted" and run.customer_submission_version != cust_sub.version_number)
            or (free_sub and free_sub.status == "submitted" and run.freelancer_submission_version != free_sub.version_number)
        )
        if run.is_stale or version_mismatch:
            run.is_stale = True
            run.stale_reason = run.stale_reason or "Superseded by newer participant perspective submission."
            res.approval_status = "superseded"
            db.commit()
            raise HTTPException(
                status_code=409,
                detail="This resolution belongs to an outdated alignment comparison. Please approve on the latest alignment run.",
            )

    # Block concurrent conflicting approvals if another resolution on this finding already succeeded
    other_approved = (
        db.query(AlignmentResolution)
        .filter(
            AlignmentResolution.finding_id == finding.id,
            AlignmentResolution.id != res.id,
            AlignmentResolution.approval_status == "mutually_approved",
        )
        .first()
    )
    if other_approved is not None:
        res.approval_status = "superseded"
        db.commit()
        raise HTTPException(
            status_code=409,
            detail="Another resolution for this finding has already been mutually approved.",
        )

    now = datetime.now(timezone.utc)
    if not payload.approve:
        res.approval_status = "rejected"
        log_audit(db, "alignai_resolution_rejected", "alignment_resolution", res.id, project_id=project.id, user_id=current_user.id)
        db.commit()
        db.refresh(res)
        return {
            "resolution": _serialize_resolution(res),
            "finding_status": finding.alignment_status,
            "mutually_approved": False,
            "already_applied": False,
        }

    # Record participant approval (idempotent if same user clicks approve twice while waiting on counterpart)
    if member.role == "customer":
        if not res.customer_approved:
            res.customer_approved = True
            res.customer_approved_at = now
    else:
        if not res.freelancer_approved:
            res.freelancer_approved = True
            res.freelancer_approved_at = now

    mutually_approved = bool(res.customer_approved and res.freelancer_approved)
    new_score = run.alignment_score if run else None
    sync_summary: dict[str, Any] = {}

    if mutually_approved and res.applied_at is None:
        res.approval_status = "mutually_approved"
        res.applied_at = now
        finding.alignment_status = "resolved"

        # Supersede any competing pending resolutions for the same finding
        competing = (
            db.query(AlignmentResolution)
            .filter(
                AlignmentResolution.finding_id == finding.id,
                AlignmentResolution.id != res.id,
                AlignmentResolution.approval_status == "pending_counterpart_approval",
            )
            .all()
        )
        for comp_res in competing:
            comp_res.approval_status = "superseded"

        # Deterministically recalculate AlignmentRun score
        if run:
            f_dicts = [
                {
                    "topic_title": f.topic_title,
                    "alignment_status": f.alignment_status,
                    "impact_level": f.impact_level,
                    "exact_difference": f.exact_difference,
                }
                for f in run.findings
            ]
            recalc = compute_deterministic_alignment_score(f_dicts)
            run.alignment_score = recalc["alignment_score"]
            run.score_breakdown = {**recalc["breakdown"], "coverage": (run.score_breakdown or {}).get("coverage", {})}
            run.critical_mismatches = recalc["critical_mismatches"]
            new_score = run.alignment_score

        # SECTION 7: Full structured requirement, clarification, brief JSON+MD, readiness & task synchronization!
        sync_summary = _synchronize_structured_records_on_mutual_approval(
            db=db,
            project=project,
            finding=finding,
            res=res,
            current_user=current_user,
            now=now,
        )
        res.sync_summary_json = sync_summary

        index_project_record(
            db,
            project.id,
            "alignment_resolution",
            res.id,
            f"AlignAI RESOLVED [{finding.topic_title}]: {res.proposed_text}",
            visibility="shared",
        )
        notify_project_members(
            db,
            project.id,
            exclude_user_id=current_user.id,
            kind="alignai_resolved",
            title=f"Expectation mismatch resolved on {project.title}",
            message=f"Both parties approved the resolution for '{finding.topic_title}'. Alignment score updated to {new_score}%.",
        )

    log_audit(
        db,
        "alignai_resolution_approved",
        "alignment_resolution",
        res.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"mutually_approved": mutually_approved, "new_alignment_score": new_score},
    )
    db.commit()
    db.refresh(res)
    event_bus.publish(
        project.id,
        "alignai_resolved",
        {"finding_id": finding.id, "resolution_id": res.id, "mutually_approved": mutually_approved, "alignment_score": new_score},
    )
    return {
        "resolution": _serialize_resolution(res),
        "finding_status": finding.alignment_status,
        "mutually_approved": mutually_approved,
        "already_applied": False,
        "idempotent_replay": False,
        "new_alignment_score": new_score,
        "sync_summary": sync_summary,
    }
