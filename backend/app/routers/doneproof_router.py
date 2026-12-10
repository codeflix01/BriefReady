"""DoneProof V8 Router — Strict Approved-Scope Criteria, Mutual Criterion Approval,
Job Lifecycle, Human Review, Explicit Waivers & Final Acceptance."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.briefdna_engine import sync_project_graph
from app.ai.agents.document_agent import extract_multimodal_source_async
from app.ai.agents.doneproof_engine import (
    browser_verifier_status,
    classify_criterion,
    evaluate_run_staleness,
    execute_verification_run,
    generate_acceptance_criteria_from_brief,
    get_mutually_approved_brief,
    recover_stale_verification_runs,
)
from app.database import get_db
from app.models.entities import (
    AcceptanceCriterion,
    AcceptanceWaiver,
    BriefVersion,
    DeliveryEvidence,
    Project,
    ProjectAcceptance,
    User,
    VerificationRun,
)
from app.security.auth import (
    content_sha256,
    get_current_user,
    log_audit,
    require_project_membership,
    validate_safe_external_url,
    validate_upload,
)
from app.services.project_service import event_bus, notify_project_members

router = APIRouter(prefix="/api", tags=["DoneProof (Delivery Verification & Acceptance)"])


class CriterionCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=220)
    expected_behavior: str = Field(..., min_length=5, max_length=2000)
    category: str = Field(
        default="functionally_testable",
        pattern="^(machine_verifiable|document_verifiable|screenshot_verifiable|functionally_testable|subjective|human_review_required|currently_unverifiable)$",
    )
    verification_method: str = Field(
        default="semantic_nli",
        pattern="^(playwright_browser|http_dom|semantic_nli|document_check|human_review)$",
    )
    required_evidence: str = ""
    requirement_id: Optional[str] = None
    is_proposal: bool = True  # Server ALWAYS creates new custom criteria as proposals until mutually approved!


class CriterionHumanReviewRequest(BaseModel):
    status: str = Field(..., pattern="^(approved|rejected)$")
    note: str = Field(default="", max_length=1500)


class MutualWaiverCreateRequest(BaseModel):
    criterion_id: str = Field(..., min_length=4, max_length=64)
    verification_run_id: str = Field(..., min_length=4, max_length=64)
    reason: str = Field(..., min_length=10, max_length=2000)


class VerifyRunRequest(BaseModel):
    target_url: Optional[str] = Field(default=None, max_length=2048)


class FinalAcceptanceRequest(BaseModel):
    decision: str = Field(..., pattern="^(accepted|revisions_requested)$")
    notes: str = Field(default="", max_length=2000)
    verification_run_id: Optional[str] = None
    unverified_acknowledged: bool = False
    waiver_reason: str = Field(default="", max_length=2000)


def _serialize_criterion(ac: AcceptanceCriterion) -> dict:
    return {
        "id": ac.id,
        "criterion_code": ac.criterion_code,
        "criterion_version": ac.criterion_version,
        "requirement_id": ac.requirement_id,
        "brief_version_id": ac.brief_version_id,
        "approved_brief_hash": ac.approved_brief_hash,
        "title": ac.title,
        "expected_behavior": ac.expected_behavior,
        "category": ac.category,
        "verification_method": ac.verification_method,
        "required_evidence": ac.required_evidence,
        "structured_spec": ac.structured_spec_json or {},
        "is_approved_baseline": ac.is_approved_baseline,
        "is_proposal": ac.is_proposal,
        "freelancer_approved": bool(ac.freelancer_approved_by_id or ac.is_approved_baseline),
        "customer_approved": bool(ac.customer_approved_by_id or ac.is_approved_baseline),
        "human_review_status": ac.human_review_status,
        "human_review_note": ac.human_review_note,
        "human_reviewed_by_name": ac.human_reviewed_by_name,
        "human_reviewed_at": ac.human_reviewed_at.isoformat() if ac.human_reviewed_at else None,
        "created_at": ac.created_at.isoformat() if ac.created_at else None,
    }


def _serialize_evidence(e: DeliveryEvidence) -> dict:
    return {
        "id": e.id,
        "evidence_type": e.evidence_type,
        "title": e.title,
        "filename": e.filename,
        "source_url": e.source_url,
        "content_text": (e.content_text or "")[:1200],
        "content_hash": e.content_hash,
        "mime_type": e.mime_type,
        "size_bytes": e.size_bytes,
        "linked_requirement_ids": e.linked_requirement_ids_json or [],
        "linked_criterion_ids": e.linked_criterion_ids_json or [],
        "processing_status": e.processing_status,
        "extraction_warnings": e.extraction_warnings_json or [],
        "uploaded_by_role": e.uploaded_by_role,
        "created_at": e.created_at.isoformat() if e.created_at else None,
    }


def _serialize_waiver(w: AcceptanceWaiver, crit_map: dict[str, AcceptanceCriterion]) -> dict:
    c = crit_map.get(w.criterion_id)
    return {
        "id": w.id,
        "criterion_id": w.criterion_id,
        "criterion_code": c.criterion_code if c else "",
        "criterion_title": c.title if c else "",
        "brief_version_id": w.brief_version_id,
        "approved_brief_hash": w.approved_brief_hash,
        "verification_run_id": w.verification_run_id,
        "requested_by_role": w.requested_by_role,
        "requested_by_name": w.requested_by_name,
        "reason": w.reason,
        "freelancer_approved": bool(w.freelancer_approved_by_id),
        "customer_approved": bool(w.customer_approved_by_id),
        "status": w.status,
        "created_at": w.created_at.isoformat() if w.created_at else None,
        "approved_at": w.approved_at.isoformat() if w.approved_at else None,
    }


def _serialize_run(
    run: VerificationRun,
    crit_map: dict[str, AcceptanceCriterion],
    db: Optional[Session] = None,
) -> dict:
    is_stale, stale_reason = (evaluate_run_staleness(db, run.project_id, run) if db is not None else (False, None))
    return {
        "id": run.id,
        "brief_version_id": run.brief_version_id,
        "approved_brief_hash": run.approved_brief_hash,
        "criterion_set_fingerprint": run.criterion_set_fingerprint,
        "evidence_set_fingerprint": run.evidence_set_fingerprint,
        "method_version": run.method_version,
        "is_stale": is_stale,
        "stale_reason": stale_reason,
        "worker_execution_id": run.worker_execution_id,
        "target_url": run.target_url,
        "status": run.status,
        "browser_engine_used": run.browser_engine_used,
        "summary": run.summary_json or {},
        "limitations": run.limitations_json or [],
        "error_message": run.error_message,
        "screenshots": run.screenshots_json or [],
        "duration_ms": run.duration_ms,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "completed_at": run.completed_at.isoformat() if run.completed_at else None,
        "results": [
            {
                "id": r.id,
                "criterion_id": r.criterion_id,
                "criterion_code": crit_map[r.criterion_id].criterion_code if r.criterion_id in crit_map else "",
                "criterion_title": crit_map[r.criterion_id].title if r.criterion_id in crit_map else "",
                "requirement_id": r.requirement_id,
                "status": r.status,
                "verification_method": r.verification_method,
                "supporting_evidence_ids": r.supporting_evidence_ids_json or [],
                "observed_result": r.observed_result,
                "expected_condition": r.expected_condition,
                "explanation": r.explanation,
                "limitations": r.limitations,
                "corrective_action": r.corrective_action,
                "browser_checks": r.browser_checks_json or [],
                "nli_label": r.nli_label,
                "nli_confidence": r.nli_confidence,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in run.results
        ],
    }


@router.get("/projects/{project_id}/doneproof")
def get_doneproof_state(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    recover_stale_verification_runs(db, project.id)
    approved_brief = get_mutually_approved_brief(db, project.id)

    criteria = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.project_id == project.id)
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )
    if not criteria:
        criteria = generate_acceptance_criteria_from_brief(db, project)
    crit_map = {c.id: c for c in criteria}

    evidences = (
        db.query(DeliveryEvidence)
        .filter(DeliveryEvidence.project_id == project.id)
        .order_by(DeliveryEvidence.created_at.desc())
        .all()
    )
    runs = (
        db.query(VerificationRun)
        .filter(VerificationRun.project_id == project.id)
        .order_by(VerificationRun.created_at.desc())
        .limit(10)
        .all()
    )
    acceptances = (
        db.query(ProjectAcceptance)
        .filter(ProjectAcceptance.project_id == project.id)
        .order_by(ProjectAcceptance.created_at.desc())
        .all()
    )
    waivers = (
        db.query(AcceptanceWaiver)
        .filter(AcceptanceWaiver.project_id == project.id)
        .order_by(AcceptanceWaiver.created_at.desc())
        .all()
    )
    return {
        "project_id": project.id,
        "viewer_role": member.role,
        "has_approved_brief": approved_brief is not None,
        "approved_brief_version": approved_brief.version_number if approved_brief else None,
        "approved_brief_hash": approved_brief.content_hash if approved_brief else None,
        "browser_runtime": browser_verifier_status(),
        "criteria": [_serialize_criterion(c) for c in criteria],
        "evidence": [_serialize_evidence(e) for e in evidences],
        "latest_run": _serialize_run(runs[0], crit_map, db=db) if runs else None,
        "run_history": [
            {
                "id": r.id,
                "status": r.status,
                "is_stale": evaluate_run_staleness(db, project.id, r)[0],
                "target_url": r.target_url,
                "browser_engine_used": r.browser_engine_used,
                "worker_execution_id": r.worker_execution_id,
                "summary": r.summary_json or {},
                "duration_ms": r.duration_ms,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in runs
        ],
        "waivers": [_serialize_waiver(w, crit_map) for w in waivers],
        "acceptances": [
            {
                "id": a.id,
                "decision": a.decision,
                "accepted_by_name": a.accepted_by_name,
                "accepted_by_role": a.accepted_by_role,
                "notes": a.notes,
                "unverified_acknowledged": a.unverified_acknowledged,
                "waiver_reason": a.waiver_reason,
                "waivers": a.waivers_json or [],
                "blocking_summary": a.blocking_summary_json or {},
                "verification_run_id": a.verification_run_id,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in acceptances
        ],
    }


@router.post("/projects/{project_id}/doneproof/criteria/generate")
def regenerate_criteria(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    approved_brief = get_mutually_approved_brief(db, project.id)
    criteria = generate_acceptance_criteria_from_brief(db, project)
    sync_project_graph(db, project.id)
    return {
        "ok": True,
        "has_approved_brief": approved_brief is not None,
        "count": len(criteria),
        "criteria": [_serialize_criterion(c) for c in criteria],
    }


@router.post("/projects/{project_id}/doneproof/criteria", status_code=status.HTTP_201_CREATED)
def add_criterion(
    project_id: str,
    payload: CriterionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Add a proposed acceptance criterion.

    SECURITY: A single participant can NEVER directly promote a custom criterion to
    `is_approved_baseline=True`. It always starts as a proposal (`is_proposal=True`)
    with the creator's role pre-approved, and requires the counterpart's approval via
    `POST /doneproof/criteria/{criterion_id}/approve` to become authoritative!
    """
    project, member = require_project_membership(db, project_id, current_user)
    existing_count = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).count()
    approved_brief = get_mutually_approved_brief(db, project.id)

    inferred = classify_criterion(
        SimpleNamespace(
            title=payload.title.strip(),
            description=payload.expected_behavior.strip(),
            requirement_type="functional",
        ),
        project.category or "",
    )
    ac = AcceptanceCriterion(
        project_id=project.id,
        brief_version_id=approved_brief.id if approved_brief else None,
        approved_brief_hash=approved_brief.content_hash if approved_brief else None,
        requirement_id=payload.requirement_id,
        criterion_code=f"AC-{existing_count + 1:03d}",
        criterion_version=1,
        title=payload.title.strip(),
        expected_behavior=payload.expected_behavior.strip(),
        category=payload.category,
        verification_method=payload.verification_method,
        required_evidence=payload.required_evidence.strip() or inferred["required_evidence"],
        structured_spec_json=inferred["structured_spec"],
        # Always start as proposal — single user cannot bypass mutual approval!
        is_approved_baseline=False,
        is_proposal=True,
        freelancer_approved_by_id=current_user.id if member.role == "freelancer" else None,
        customer_approved_by_id=current_user.id if member.role == "customer" else None,
    )
    db.add(ac)
    log_audit(db, "criterion_proposed", "acceptance_criterion", ac.id, project_id=project.id, user_id=current_user.id, details={"role": member.role, "title": ac.title})
    db.commit()
    db.refresh(ac)
    sync_project_graph(db, project.id)
    return _serialize_criterion(ac)


@router.post("/projects/{project_id}/doneproof/criteria/{criterion_id}/approve")
def approve_proposed_criterion(
    project_id: str,
    criterion_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mutually approve a proposed acceptance criterion (requires BOTH freelancer and customer)."""
    project, member = require_project_membership(db, project_id, current_user)
    ac = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.id == criterion_id, AcceptanceCriterion.project_id == project.id)
        .first()
    )
    if not ac:
        raise HTTPException(status_code=404, detail="Acceptance criterion not found.")
    approved_brief = get_mutually_approved_brief(db, project.id)
    if not approved_brief:
        raise HTTPException(
            status_code=409,
            detail="Project brief must be mutually approved before criteria can be promoted to the authoritative verification baseline.",
        )

    if member.role == "freelancer":
        ac.freelancer_approved_by_id = current_user.id
    else:
        ac.customer_approved_by_id = current_user.id

    mutually_approved = bool(ac.freelancer_approved_by_id and ac.customer_approved_by_id)
    if mutually_approved:
        ac.is_approved_baseline = True
        ac.is_proposal = False
        ac.brief_version_id = approved_brief.id
        ac.approved_brief_hash = approved_brief.content_hash

    log_audit(
        db,
        "criterion_approved",
        "acceptance_criterion",
        ac.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"role": member.role, "mutually_approved": mutually_approved},
    )
    db.commit()
    db.refresh(ac)
    sync_project_graph(db, project.id)
    return {
        **_serialize_criterion(ac),
        "mutually_approved": mutually_approved,
    }


@router.post("/projects/{project_id}/doneproof/criteria/{criterion_id}/human-review")
def record_criterion_human_review(
    project_id: str,
    criterion_id: str,
    payload: CriterionHumanReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """V9 Strict Human Review:
    - Freelancers CANNOT self-approve their own delivery obligations (`403`).
    - Requires an active mutually approved brief and baseline criterion (`409`).
    - Restricted to subjective/human-review/partial/unverifiable checks; CANNOT override an automated `failed` check (`409`).
    """
    project, member = require_project_membership(db, project_id, current_user)
    if payload.status == "approved" and member.role != "customer":
        raise HTTPException(
            status_code=403,
            detail="Only the customer can approve delivery obligations via Human Review. Freelancers cannot self-approve deliverables.",
        )

    approved_brief = get_mutually_approved_brief(db, project.id)
    if not approved_brief:
        raise HTTPException(
            status_code=409,
            detail="Human review is disabled until the project brief is mutually approved.",
        )

    ac = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.id == criterion_id, AcceptanceCriterion.project_id == project.id)
        .first()
    )
    if not ac:
        raise HTTPException(status_code=404, detail="Acceptance criterion not found.")
    if not ac.is_approved_baseline or ac.approved_brief_hash != approved_brief.content_hash:
        raise HTTPException(
            status_code=409,
            detail="Criterion is a proposal or belongs to an older brief version. Only criteria bound to the active mutually approved brief can be reviewed.",
        )

    latest_run = (
        db.query(VerificationRun)
        .filter(VerificationRun.project_id == project.id)
        .order_by(VerificationRun.created_at.desc())
        .first()
    )
    latest_res = next((r for r in (latest_run.results if latest_run else []) if r.criterion_id == ac.id), None)
    if payload.status == "approved":
        if latest_res and latest_res.status == "failed":
            raise HTTPException(
                status_code=409,
                detail="Cannot manually approve a criterion whose verification check FAILED. Fix and re-verify or use Mutual Waiver.",
            )
        eligible_category = ac.category in {"subjective", "human_review_required"} or ac.verification_method == "human_review"
        eligible_result = bool(
            latest_res and latest_res.status in {"human_review_required", "partially_verified", "verification_unavailable", "insufficient_evidence"}
        )
        if not (eligible_category or eligible_result):
            raise HTTPException(
                status_code=409,
                detail="Run automated DoneProof verification before manually reviewing objective machine-verifiable criteria.",
            )

    ac.human_review_status = payload.status
    ac.human_review_note = payload.note.strip()
    ac.human_reviewed_by_name = f"{current_user.full_name} ({member.role})"
    ac.human_reviewed_at = datetime.now(timezone.utc)
    log_audit(
        db,
        "criterion_human_reviewed",
        "acceptance_criterion",
        ac.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"status": payload.status, "role": member.role, "approved_brief_hash": approved_brief.content_hash},
    )
    db.commit()
    db.refresh(ac)
    return _serialize_criterion(ac)


@router.post("/projects/{project_id}/doneproof/waivers", status_code=status.HTTP_201_CREATED)
def propose_mutual_waiver(
    project_id: str,
    payload: MutualWaiverCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """V9 Strict Mutual Waiver Proposal:
    Validates project ownership, active mutually approved brief hash, criterion version/hash binding,
    non-stale current verification run & evidence fingerprint, and non-verified criterion result."""
    project, member = require_project_membership(db, project_id, current_user)
    approved_brief = get_mutually_approved_brief(db, project.id)
    if not approved_brief:
        raise HTTPException(status_code=409, detail="Cannot propose a waiver without a mutually approved brief.")
    ac = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.id == payload.criterion_id, AcceptanceCriterion.project_id == project.id)
        .first()
    )
    if not ac:
        raise HTTPException(status_code=404, detail="Acceptance criterion not found.")
    if not ac.is_approved_baseline or ac.approved_brief_hash != approved_brief.content_hash:
        raise HTTPException(status_code=409, detail="Criterion does not match the active mutually approved brief version.")

    run = (
        db.query(VerificationRun)
        .filter(VerificationRun.id == payload.verification_run_id, VerificationRun.project_id == project.id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Referenced verification run not found for this project.")
    if run.status not in {"completed", "partially_completed"}:
        raise HTTPException(status_code=409, detail=f"Cannot propose waiver for non-completed verification run ('{run.status}').")
    is_stale, stale_reason = evaluate_run_staleness(db, project.id, run)
    if is_stale:
        raise HTTPException(status_code=409, detail=f"Cannot propose waiver against a stale verification run: {stale_reason}")

    target_res = next((r for r in run.results if r.criterion_id == ac.id), None)
    if not target_res:
        raise HTTPException(status_code=409, detail="Referenced criterion was not evaluated in this verification run.")
    if target_res.status == "verified":
        raise HTTPException(status_code=409, detail="Cannot waive a criterion that already passed verification.")

    w = AcceptanceWaiver(
        project_id=project.id,
        criterion_id=ac.id,
        brief_version_id=approved_brief.id,
        approved_brief_hash=approved_brief.content_hash,
        verification_run_id=run.id,
        requested_by_id=current_user.id,
        requested_by_role=member.role,
        requested_by_name=current_user.full_name,
        reason=payload.reason.strip(),
        freelancer_approved_by_id=current_user.id if member.role == "freelancer" else None,
        customer_approved_by_id=current_user.id if member.role == "customer" else None,
        status="pending_counterpart",
    )
    db.add(w)
    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="waiver_proposed",
        title=f"Mutual waiver requested for {ac.criterion_code}",
        message=f"{current_user.full_name} ({member.role}) proposed waiving '{ac.title}'. Your confirmation is required.",
    )
    log_audit(
        db,
        "acceptance_waiver_proposed",
        "acceptance_waiver",
        w.id,
        project_id=project.id,
        user_id=current_user.id,
        details={
            "criterion_id": ac.id,
            "criterion_version": ac.criterion_version,
            "verification_run_id": run.id,
            "evidence_set_fingerprint": run.evidence_set_fingerprint,
            "role": member.role,
        },
    )
    db.commit()
    db.refresh(w)
    return _serialize_waiver(w, {ac.id: ac})


@router.post("/projects/{project_id}/doneproof/waivers/{waiver_id}/approve")
def approve_mutual_waiver(
    project_id: str,
    waiver_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Counterpart confirms a proposed waiver -> verifies scope/run freshness before promoting to `mutually_approved`."""
    project, member = require_project_membership(db, project_id, current_user)
    approved_brief = get_mutually_approved_brief(db, project.id)
    if not approved_brief:
        raise HTTPException(status_code=409, detail="No active mutually approved brief exists.")
    w = db.query(AcceptanceWaiver).filter(AcceptanceWaiver.id == waiver_id, AcceptanceWaiver.project_id == project.id).first()
    if not w:
        raise HTTPException(status_code=404, detail="Acceptance waiver not found.")
    if w.status == "rejected":
        raise HTTPException(status_code=409, detail="This waiver was already rejected.")
    if w.approved_brief_hash != approved_brief.content_hash:
        raise HTTPException(status_code=409, detail="Waiver belongs to an outdated brief version and is no longer valid.")

    ac = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.id == w.criterion_id, AcceptanceCriterion.project_id == project.id).first()
    if not ac or not ac.is_approved_baseline or ac.approved_brief_hash != approved_brief.content_hash:
        raise HTTPException(status_code=409, detail="Associated criterion is no longer part of the active approved baseline.")

    run = (
        db.query(VerificationRun)
        .filter(VerificationRun.id == w.verification_run_id, VerificationRun.project_id == project.id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=409, detail="Referenced verification run for this waiver no longer exists.")
    is_stale, stale_reason = evaluate_run_staleness(db, project.id, run)
    if is_stale:
        raise HTTPException(status_code=409, detail=f"Waiver cannot be approved because verification state is now stale ({stale_reason}).")

    if (member.role == "freelancer" and w.freelancer_approved_by_id) or (member.role == "customer" and w.customer_approved_by_id):
        raise HTTPException(status_code=409, detail="Your role has already signed this waiver; confirmation from the counterpart is required.")

    if member.role == "freelancer":
        w.freelancer_approved_by_id = current_user.id
    else:
        w.customer_approved_by_id = current_user.id

    mutually_approved = bool(
        w.freelancer_approved_by_id
        and w.customer_approved_by_id
        and w.freelancer_approved_by_id != w.customer_approved_by_id
    )
    if mutually_approved:
        w.status = "mutually_approved"
        w.approved_at = datetime.now(timezone.utc)

    log_audit(
        db,
        "acceptance_waiver_approved",
        "acceptance_waiver",
        w.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"role": member.role, "mutually_approved": mutually_approved, "verification_run_id": run.id},
    )
    db.commit()
    db.refresh(w)
    return {
        **_serialize_waiver(w, {ac.id: ac}),
        "mutually_approved": mutually_approved,
    }


@router.post("/projects/{project_id}/doneproof/waivers/{waiver_id}/reject")
def reject_mutual_waiver(
    project_id: str,
    waiver_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    w = db.query(AcceptanceWaiver).filter(AcceptanceWaiver.id == waiver_id, AcceptanceWaiver.project_id == project.id).first()
    if not w:
        raise HTTPException(status_code=404, detail="Acceptance waiver not found.")
    w.status = "rejected"
    log_audit(db, "acceptance_waiver_rejected", "acceptance_waiver", w.id, project_id=project.id, user_id=current_user.id, details={"role": member.role})
    db.commit()
    db.refresh(w)
    ac = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.id == w.criterion_id).first()
    return _serialize_waiver(w, {ac.id: ac} if ac else {})


@router.post("/projects/{project_id}/doneproof/evidence", status_code=status.HTTP_201_CREATED)
async def upload_delivery_evidence(
    project_id: str,
    evidence_type: str = Form(default="text"),
    title: str = Form(default="Delivery Evidence"),
    content_text: str = Form(default=""),
    source_url: str = Form(default=""),
    linked_requirement_ids: str = Form(default=""),
    linked_criterion_ids: str = Form(default=""),
    file: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    req_ids = [x.strip() for x in linked_requirement_ids.split(",") if x.strip()]
    crit_ids = [x.strip() for x in linked_criterion_ids.split(",") if x.strip()]

    extracted_text = (content_text or "").strip()
    filename: Optional[str] = None
    mime_type: Optional[str] = None
    size_bytes = len(extracted_text.encode("utf-8"))
    proc_status = "ok"
    warnings: list[str] = []
    clean_url: Optional[str] = None
    c_hash = ""

    if file is not None:
        raw = await file.read()
        safe_name = validate_upload(file.filename or "evidence.txt", len(raw), raw_bytes=raw)
        filename = safe_name
        mime_type = file.content_type
        size_bytes = len(raw)
        c_hash = hashlib.sha256(raw).hexdigest()
        ext = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
        doc_res = await extract_multimodal_source_async(
            filename=safe_name,
            raw_bytes=raw,
            source_kind="delivery_screenshot" if ext in {".png", ".jpg", ".jpeg", ".webp"} else None,
            allow_vision=True,
        )
        extracted_text = (extracted_text + "\n" + (doc_res.content_text or "")).strip()
        proc_status = doc_res.extraction_status
        warnings.extend(doc_res.warnings or [])
        if ext in {".png", ".jpg", ".jpeg", ".webp"}:
            evidence_type = "screenshot" if evidence_type == "text" else evidence_type
            if doc_res.vision_summary and doc_res.vision_summary not in extracted_text:
                extracted_text = (extracted_text + f"\n[Vision Observation ({doc_res.vision_model_used or 'vision'})]: {doc_res.vision_summary}").strip()
        elif ext in {".pdf", ".docx", ".txt", ".md"}:
            evidence_type = "document" if evidence_type == "text" else evidence_type
    elif source_url.strip():
        evidence_type = "website_url"
        import os
        allow_test = (
            os.getenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "").lower() in {"1", "true", "yes"}
            and os.getenv("APP_ENV", "development").lower() != "production"
        )
        if not allow_test:
            clean_url = validate_safe_external_url(source_url.strip())
            url_res = await extract_multimodal_source_async(url=clean_url)
            extracted_text = (extracted_text + "\n" + (url_res.content_text or "")).strip()
            proc_status = url_res.extraction_status
            warnings.extend(url_res.warnings or [])
        else:
            clean_url = source_url.strip()
        size_bytes = len(clean_url.encode("utf-8"))
        c_hash = content_sha256(clean_url + "|" + extracted_text)
    else:
        if not extracted_text:
            raise HTTPException(status_code=400, detail="Provide delivery text, an uploaded file/screenshot, or a public website URL.")
        c_hash = content_sha256(extracted_text)

    ev = DeliveryEvidence(
        project_id=project.id,
        uploaded_by_id=current_user.id,
        uploaded_by_role=member.role,
        evidence_type=evidence_type,
        title=(title or filename or clean_url or "Delivery Evidence").strip()[:240],
        filename=filename,
        source_url=clean_url,
        content_text=extracted_text,
        content_hash=c_hash,
        mime_type=mime_type,
        size_bytes=size_bytes,
        linked_requirement_ids_json=req_ids,
        linked_criterion_ids_json=crit_ids,
        processing_status=proc_status,
        extraction_warnings_json=warnings,
    )
    db.add(ev)
    log_audit(db, "delivery_evidence_uploaded", "delivery_evidence", ev.id, project_id=project.id, user_id=current_user.id, details={"evidence_type": evidence_type, "filename": filename, "url": clean_url})
    db.commit()
    db.refresh(ev)
    sync_project_graph(db, project.id)
    return _serialize_evidence(ev)


@router.delete("/projects/{project_id}/doneproof/evidence/{evidence_id}")
def delete_delivery_evidence(
    project_id: str,
    evidence_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    ev = db.query(DeliveryEvidence).filter(DeliveryEvidence.id == evidence_id, DeliveryEvidence.project_id == project.id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Delivery evidence not found.")
    db.delete(ev)
    db.commit()
    sync_project_graph(db, project.id)
    return {"ok": True, "deleted_id": evidence_id}


@router.post("/projects/{project_id}/doneproof/verify")
def run_doneproof_verification(
    project_id: str,
    payload: VerifyRunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    clean_target_url = payload.target_url.strip() if payload.target_url else None
    if clean_target_url:
        import os
        allow_test = (
            os.getenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "").lower() in {"1", "true", "yes"}
            and os.getenv("APP_ENV", "development").lower() != "production"
        )
        if not allow_test:
            clean_target_url = validate_safe_external_url(clean_target_url)

    approved_brief = get_mutually_approved_brief(db, project.id)
    if not approved_brief:
        raise HTTPException(
            status_code=409,
            detail="Cannot execute authoritative DoneProof verification until the project brief is mutually approved by both freelancer and customer.",
        )

    run = execute_verification_run(db, project, triggered_by_id=current_user.id, target_url=clean_target_url)
    criteria = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).all()
    crit_map = {c.id: c for c in criteria}
    log_audit(db, "doneproof_verification_run", "verification_run", run.id, project_id=project.id, user_id=current_user.id, details={"status": run.status, "summary": run.summary_json})
    db.commit()
    sync_project_graph(db, project.id)
    event_bus.publish(project.id, "doneproof_verified", {"run_id": run.id, "status": run.status})
    return _serialize_run(run, crit_map, db=db)


@router.post("/projects/{project_id}/doneproof/runs/{run_id}/cancel")
def cancel_verification_run(
    project_id: str,
    run_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    run = db.query(VerificationRun).filter(VerificationRun.id == run_id, VerificationRun.project_id == project.id).first()
    if not run:
        raise HTTPException(status_code=404, detail="Verification run not found.")
    if run.status in {"completed", "failed", "cancelled"}:
        return {"ok": True, "id": run.id, "status": run.status}
    run.status = "cancelled"
    run.completed_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True, "id": run.id, "status": run.status}


@router.get("/projects/{project_id}/doneproof/report")
def get_doneproof_report(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    approved_brief = get_mutually_approved_brief(db, project.id)
    criteria = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).order_by(AcceptanceCriterion.criterion_code.asc()).all()
    crit_map = {c.id: c for c in criteria}
    latest_run = db.query(VerificationRun).filter(VerificationRun.project_id == project.id).order_by(VerificationRun.created_at.desc()).first()
    evidences = db.query(DeliveryEvidence).filter(DeliveryEvidence.project_id == project.id).all()
    waivers = db.query(AcceptanceWaiver).filter(AcceptanceWaiver.project_id == project.id).order_by(AcceptanceWaiver.created_at.desc()).all()
    acceptances = db.query(ProjectAcceptance).filter(ProjectAcceptance.project_id == project.id).order_by(ProjectAcceptance.created_at.desc()).all()
    mutually_waived_ids = {
        w.criterion_id for w in waivers
        if w.status == "mutually_approved" and (not approved_brief or w.approved_brief_hash == approved_brief.content_hash)
    }

    md_lines = [
        f"# DoneProof Delivery Verification Report — {project.title}",
        f"- **Approved Scope Version:** {approved_brief.label if approved_brief else 'NONE (Not mutually approved)'}",
        f"- **Approved Content Hash:** `{approved_brief.content_hash if approved_brief else 'n/a'}`",
        f"- **Verification Job ID:** `{latest_run.id if latest_run else 'None'}` (Status: `{latest_run.status if latest_run else 'n/a'}`)",
        f"- **Browser Engine Used:** `{latest_run.browser_engine_used if latest_run else 'Not run yet'}` (Worker: `{latest_run.worker_execution_id if latest_run else 'n/a'}`)",
        f"- **Target URL:** {latest_run.target_url if (latest_run and latest_run.target_url) else 'None'}",
        f"- **Execution Duration:** {latest_run.duration_ms if latest_run else 0} ms",
        "",
        "## Submitted Delivery Evidence",
    ]
    if evidences:
        for e in evidences:
            md_lines.append(f"- **{e.title}** (`{e.evidence_type}`, sha256:`{e.content_hash[:16]}`, uploaded by {e.uploaded_by_role})")
    else:
        md_lines.append("- No delivery evidence submitted.")

    md_lines.extend(["", "## Criterion-Level Verification Results"])
    if latest_run:
        for res in latest_run.results:
            c = crit_map.get(res.criterion_id)
            hr = f" | Human Review: `{c.human_review_status}` ({c.human_review_note})" if (c and c.human_review_status) else ""
            wv = " | **WAIVED (Mutually Approved — NOT Verified)**" if res.criterion_id in mutually_waived_ids else ""
            md_lines.append(f"- **{(c.criterion_code + ': ' + c.title) if c else res.criterion_id}** — `[{res.status.upper()}]` via `{res.verification_method}`{hr}{wv}")
            md_lines.append(f"  - Expected: {res.expected_condition}")
            md_lines.append(f"  - Observed: {res.observed_result}")
            if res.limitations:
                md_lines.append(f"  - Limitation: {res.limitations}")
            if res.corrective_action:
                md_lines.append(f"  - Corrective Action: {res.corrective_action}")
    else:
        md_lines.append("- No verification run executed yet.")

    md_lines.extend(["", "## Mutually Approved Waivers (Never Classified as Verified)"])
    if waivers:
        for w in waivers:
            c = crit_map.get(w.criterion_id)
            md_lines.append(
                f"- **{(c.criterion_code + ': ' + c.title) if c else w.criterion_id}** — `{w.status.upper()}` "
                f"(Requested by {w.requested_by_name} [{w.requested_by_role}]): {w.reason}"
            )
    else:
        md_lines.append("- No contractual waivers recorded.")

    md_lines.extend(["", "## Final Human Acceptance & Waiver Records"])
    if acceptances:
        for a in acceptances:
            waiver = f" | Waiver Reason: {a.waiver_reason}" if a.waiver_reason else ""
            md_lines.append(f"- **{a.decision.upper()}** by {a.accepted_by_name} ({a.accepted_by_role}) at {a.created_at.isoformat()} — {a.notes or 'No notes'}{waiver}")
    else:
        md_lines.append("- Pending explicit human confirmation.")

    return {
        "project_id": project.id,
        "project_title": project.title,
        "approved_brief_version": approved_brief.label if approved_brief else None,
        "approved_brief_hash": approved_brief.content_hash if approved_brief else None,
        "latest_run": _serialize_run(latest_run, crit_map, db=db) if latest_run else None,
        "evidence_count": len(evidences),
        "waivers_count": len(waivers),
        "acceptances_count": len(acceptances),
        "markdown_report": "\n".join(md_lines),
    }


@router.post("/projects/{project_id}/doneproof/accept")
def record_final_acceptance(
    project_id: str,
    payload: FinalAcceptanceRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """V9 Zero-Bypass Final Human Acceptance:
    - Requires a mutually approved brief.
    - For `decision == 'accepted'`, REQUIRES a completed/partially_completed non-stale VerificationRun
      bound strictly to the active `approved_brief.content_hash`, current approved criteria fingerprint,
      and current delivery evidence fingerprint (zero no-run or stale-run bypass!).
    - Counts `partially_verified` in unresolved blocking checks.
    - Failed criteria ALWAYS require a mutually approved `AcceptanceWaiver` (both freelancer & customer).
    - Freelancer can NEVER unilaterally waive unresolved/unverified obligations.
    """
    project, member = require_project_membership(db, project_id, current_user)
    approved_brief = get_mutually_approved_brief(db, project.id)
    if not approved_brief:
        raise HTTPException(
            status_code=409,
            detail="Cannot record final delivery acceptance before a mutually approved project brief exists.",
        )

    run = (
        db.query(VerificationRun).filter(VerificationRun.id == payload.verification_run_id, VerificationRun.project_id == project.id).first()
        if payload.verification_run_id
        else db.query(VerificationRun).filter(VerificationRun.project_id == project.id).order_by(VerificationRun.created_at.desc()).first()
    )
    criteria = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).all()
    crit_map = {c.id: c for c in criteria}

    if payload.verification_run_id and run is None:
        raise HTTPException(
            status_code=404,
            detail="Referenced verification run was not found for this project.",
        )

    if payload.decision == "accepted":
        if run is None:
            raise HTTPException(
                status_code=409,
                detail="Acceptance blocked: no DoneProof verification run has been executed yet. Run DoneProof verification against the current mutually approved scope before recording final acceptance.",
            )
        if run.status not in {"completed", "partially_completed"} or len(run.results) == 0:
            raise HTTPException(
                status_code=409,
                detail=f"Acceptance blocked: verification run status is '{run.status}' with {len(run.results)} evaluated criterion result(s). A completed verification run is required before acceptance.",
            )
        is_stale, stale_reason = evaluate_run_staleness(db, project.id, run)
        if is_stale:
            raise HTTPException(
                status_code=409,
                detail=f"Acceptance blocked: verification run is stale and cannot certify current scope ({stale_reason}). Re-run DoneProof verification first.",
            )

    active_mutual_waivers = (
        {
            w.criterion_id: w
            for w in db.query(AcceptanceWaiver)
            .filter(
                AcceptanceWaiver.project_id == project.id,
                AcceptanceWaiver.status == "mutually_approved",
                AcceptanceWaiver.approved_brief_hash == approved_brief.content_hash,
                AcceptanceWaiver.verification_run_id == run.id,
                AcceptanceWaiver.freelancer_approved_by_id.isnot(None),
                AcceptanceWaiver.customer_approved_by_id.isnot(None),
            )
            .all()
            if w.freelancer_approved_by_id != w.customer_approved_by_id
        }
        if run is not None
        else {}
    )

    blocking_summary = {
        "failed": 0,
        "insufficient_evidence": 0,
        "human_review_required": 0,
        "verification_unavailable": 0,
        "partially_verified": 0,
        "mutually_waived": 0,
    }
    waived_items: list[dict] = []
    unwaived_failed: list[dict] = []

    if run:
        for res in run.results:
            c = crit_map.get(res.criterion_id)
            hr_approved = bool(c and c.human_review_status == "approved")
            has_mutual_waiver = res.criterion_id in active_mutual_waivers

            if has_mutual_waiver and res.status != "verified":
                blocking_summary["mutually_waived"] += 1
                waived_items.append({
                    "criterion_id": res.criterion_id,
                    "criterion_code": c.criterion_code if c else "",
                    "status": res.status,
                    "waiver_id": active_mutual_waivers[res.criterion_id].id,
                    "waiver_type": "mutually_approved",
                })
                continue

            if res.status == "failed":
                blocking_summary["failed"] += 1
                unwaived_failed.append({"criterion_id": res.criterion_id, "criterion_code": c.criterion_code if c else "", "status": res.status})
            elif res.status in {"insufficient_evidence", "human_review_required", "verification_unavailable", "partially_verified"} and not hr_approved:
                blocking_summary[res.status] += 1
                waived_items.append({
                    "criterion_id": res.criterion_id,
                    "criterion_code": c.criterion_code if c else "",
                    "status": res.status,
                    "waiver_type": "customer_acknowledgement",
                })

    total_non_failed_unresolved = (
        blocking_summary["insufficient_evidence"]
        + blocking_summary["human_review_required"]
        + blocking_summary["verification_unavailable"]
        + blocking_summary["partially_verified"]
    )
    total_unresolved = blocking_summary["failed"] + total_non_failed_unresolved

    if payload.decision == "accepted":
        if blocking_summary["failed"] > 0:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Acceptance blocked: {blocking_summary['failed']} approved criterion check(s) FAILED "
                    f"({', '.join(x['criterion_code'] or x['criterion_id'] for x in unwaived_failed)}). "
                    "A unilateral waiver cannot bypass failed contractual criteria — fix the delivery and re-verify, "
                    "or record a Mutually Approved Waiver confirmed by BOTH freelancer and customer."
                ),
            )
        if total_non_failed_unresolved > 0:
            if member.role == "freelancer":
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Acceptance blocked: {total_non_failed_unresolved} unresolved/partially-verified criterion check(s) remain. "
                        "A freelancer cannot unilaterally waive unresolved delivery checks — complete verification, record Human Review, "
                        "or obtain mutual waiver confirmation from the customer."
                    ),
                )
            reason_clean = (payload.waiver_reason or payload.notes or "").strip()
            if not payload.unverified_acknowledged or len(reason_clean) < 10:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Acceptance blocked: {total_non_failed_unresolved} unresolved/partially-verified criterion check(s) remain "
                        f"(partially_verified={blocking_summary['partially_verified']}, "
                        f"insufficient_evidence={blocking_summary['insufficient_evidence']}, "
                        f"human_review_required={blocking_summary['human_review_required']}, "
                        f"verification_unavailable={blocking_summary['verification_unavailable']}). "
                        "Complete Human Review, record a Mutual Waiver, or explicitly acknowledge AND enter a written waiver reason (>= 10 characters)."
                    ),
                )

    waiver_text = (
        (payload.waiver_reason or payload.notes or "").strip()
        if (payload.decision == "accepted" and (total_unresolved > 0 or blocking_summary["mutually_waived"] > 0))
        else None
    )

    rec = ProjectAcceptance(
        project_id=project.id,
        brief_version_id=approved_brief.id,
        approved_brief_hash=approved_brief.content_hash,
        verification_run_id=run.id if run else None,
        accepted_by_id=current_user.id,
        accepted_by_role=member.role,
        accepted_by_name=current_user.full_name,
        decision=payload.decision,
        notes=payload.notes.strip(),
        unverified_acknowledged=payload.unverified_acknowledged,
        waiver_reason=waiver_text,
        waivers_json=waived_items if waiver_text else [],
        blocking_summary_json=blocking_summary,
        content_hash=content_sha256(f"{project.id}|{approved_brief.content_hash}|{run.id if run else ''}|{payload.decision}|{waiver_text or ''}"),
    )
    db.add(rec)
    if payload.decision == "accepted" and member.role == "customer":
        project.status = "completed"
    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="final_acceptance",
        title=f"Final delivery {payload.decision.replace('_', ' ')}",
        message=f"{current_user.full_name} ({member.role}) recorded '{payload.decision.replace('_', ' ')}' for {project.title}.",
    )
    log_audit(
        db,
        "project_final_acceptance",
        "project_acceptance",
        rec.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"decision": payload.decision, "role": member.role, "waived_count": len(waived_items) if waiver_text else 0},
    )
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "decision": rec.decision,
        "accepted_by_name": rec.accepted_by_name,
        "accepted_by_role": rec.accepted_by_role,
        "notes": rec.notes,
        "waiver_reason": rec.waiver_reason,
        "waivers": rec.waivers_json,
        "blocking_summary": rec.blocking_summary_json,
        "approved_brief_hash": rec.approved_brief_hash,
        "project_status": project.status,
        "created_at": rec.created_at.isoformat(),
    }
