"""Versioned Project Briefs & Mutual Approval router.

Enforces immutability of approved brief versions: editing after approval creates a NEW version
rather than silently mutating the approved baseline.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.retrieval.rag_engine import index_project_record
from app.database import get_db
from app.models.entities import BriefApproval, BriefVersion, Project, User
from app.schemas.contracts import BriefApproveRequest, BriefCreateRequest, BriefUpdateRequest
from app.security.auth import content_sha256, get_current_user, log_audit, require_project_membership
from app.services.project_service import compute_brief_approval_stage, event_bus, notify_project_members, serialize_brief

router = APIRouter(prefix="/api", tags=["Briefs & Approvals"])


@router.get("/projects/{project_id}/briefs")
def list_briefs(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    briefs = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .all()
    )
    return [serialize_brief(b) for b in briefs]


@router.post("/projects/{project_id}/briefs", status_code=status.HTTP_201_CREATED)
def create_brief_version(
    project_id: str,
    payload: BriefCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    latest = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    next_ver = (latest.version_number + 1) if latest else 1
    bv = BriefVersion(
        project_id=project.id,
        version_number=next_ver,
        label=payload.label or f"Revised Draft v{next_ver}",
        status="draft",
        content_json=payload.content_json,
        markdown_text=payload.markdown_text,
        content_hash=content_sha256(payload.markdown_text),
        source_references=latest.source_references if latest else [],
        created_by_id=current_user.id,
        created_by_label=current_user.full_name,
    )
    db.add(bv)
    log_audit(db, "brief_version_created", "brief_version", bv.id, project_id=project.id, user_id=current_user.id, details={"version": next_ver})
    db.commit()
    db.refresh(bv)
    return serialize_brief(bv)


@router.patch("/briefs/{brief_id}")
def update_brief(
    brief_id: str,
    payload: BriefUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    bv = db.query(BriefVersion).filter(BriefVersion.id == brief_id).first()
    if not bv:
        raise HTTPException(status_code=404, detail="Brief version not found.")
    project, _ = require_project_membership(db, bv.project_id, current_user)

    # IMMUTABILITY GUARD: Approved briefs can NEVER be silently modified!
    if bv.status == "approved":
        latest = (
            db.query(BriefVersion)
            .filter(BriefVersion.project_id == project.id)
            .order_by(BriefVersion.version_number.desc())
            .first()
        )
        next_ver = (latest.version_number if latest else bv.version_number) + 1
        new_md = payload.markdown_text if payload.markdown_text is not None else bv.markdown_text
        new_json = payload.content_json if payload.content_json is not None else bv.content_json
        new_bv = BriefVersion(
            project_id=project.id,
            version_number=next_ver,
            label=payload.label or f"Revised Draft v{next_ver} (from Approved v{bv.version_number})",
            status="draft",
            content_json=new_json,
            markdown_text=new_md,
            content_hash=content_sha256(new_md),
            source_references=bv.source_references,
            created_by_id=current_user.id,
            created_by_label=current_user.full_name,
        )
        db.add(new_bv)
        log_audit(
            db,
            "brief_branched_from_approved",
            "brief_version",
            new_bv.id,
            project_id=project.id,
            user_id=current_user.id,
            details={"from_version": bv.version_number, "new_version": next_ver},
        )
        db.commit()
        db.refresh(new_bv)
        event_bus.publish(project.id, "brief_updated", {"version": new_bv.version_number, "status": new_bv.status})
        return serialize_brief(new_bv)

    old_hash = bv.content_hash
    if payload.label is not None:
        bv.label = payload.label.strip()
    if payload.content_json is not None:
        bv.content_json = payload.content_json
    if payload.markdown_text is not None:
        bv.markdown_text = payload.markdown_text
        bv.content_hash = content_sha256(payload.markdown_text)

    # INTEGRITY GUARD: If content changed after a single-party approval, invalidate stale approvals!
    content_changed = bv.content_hash != old_hash or payload.content_json is not None
    invalidated_approvals = 0
    if content_changed and bv.approvals:
        stale_rows = db.query(BriefApproval).filter(BriefApproval.brief_version_id == bv.id).all()
        invalidated_approvals = len(stale_rows)
        for stale in stale_rows:
            db.delete(stale)
        bv.status = "draft"
        notify_project_members(
            db,
            project.id,
            exclude_user_id=current_user.id,
            kind="brief_updated",
            title=f"{bv.label} edited — fresh approval required",
            message=f"{current_user.full_name} updated {bv.label}. Previous single-party approval was cleared so both parties review the latest content.",
        )
        log_audit(
            db,
            "brief_stale_approvals_invalidated",
            "brief_version",
            bv.id,
            project_id=project.id,
            user_id=current_user.id,
            details={"version": bv.version_number, "cleared_approvals": invalidated_approvals, "old_hash": old_hash, "new_hash": bv.content_hash},
        )
    elif payload.status is not None:
        bv.status = payload.status
        if payload.status == "under_review" and project.status == "awaiting_clarification":
            project.status = "under_review"

    index_project_record(db, project.id, "brief", bv.id, bv.markdown_text[:2500], visibility="shared")
    log_audit(db, "brief_updated", "brief_version", bv.id, project_id=project.id, user_id=current_user.id)
    db.commit()
    db.refresh(bv)
    event_bus.publish(project.id, "brief_updated", {"version": bv.version_number, "status": bv.status})
    return {
        **serialize_brief(bv),
        "stale_approvals_invalidated": invalidated_approvals,
    }


@router.post("/briefs/{brief_id}/approve")
def approve_brief(
    brief_id: str,
    payload: BriefApproveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Record a version-specific approval for the authenticated user (freelancer or customer).

    Once both freelancer and customer approve the same brief version, that version becomes
    the immutable 'approved' baseline. Approval is a product workflow record, not a legal contract.
    """
    bv = db.query(BriefVersion).filter(BriefVersion.id == brief_id).first()
    if not bv:
        raise HTTPException(status_code=404, detail="Brief version not found.")
    project, member = require_project_membership(db, bv.project_id, current_user)

    if bv.status == "superseded":
        raise HTTPException(
            status_code=409,
            detail="This brief version has been superseded by a newer version. Please review and approve the latest draft.",
        )

    latest_ver = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    if latest_ver and latest_ver.id != bv.id and latest_ver.status != "superseded":
        raise HTTPException(
            status_code=409,
            detail=f"A newer brief version ({latest_ver.label}) is active. Please review and approve {latest_ver.label} so both parties sign off on the same version.",
        )

    if payload.expected_content_hash and payload.expected_content_hash != bv.content_hash:
        raise HTTPException(
            status_code=409,
            detail="Brief content changed before your approval was recorded. Please reload and review the latest content.",
        )

    existing = (
        db.query(BriefApproval)
        .filter(BriefApproval.brief_version_id == bv.id, BriefApproval.user_id == current_user.id)
        .first()
    )
    if existing:
        stage = compute_brief_approval_stage(bv)
        msg = (
            "Mutually approved — ready for execution."
            if stage == "mutually_approved"
            else (
                "Freelancer approved. Awaiting customer approval."
                if member.role == "freelancer"
                else "Customer approved. Awaiting freelancer approval."
            )
        )
        return {
            **serialize_brief(bv),
            "idempotent_replay": True,
            "message": msg,
            "workflow_disclaimer": "Approval records scope alignment inside BriefReady and is not a legally binding contract.",
        }

    try:
        db.add(
            BriefApproval(
                brief_version_id=bv.id,
                project_id=project.id,
                user_id=current_user.id,
                user_role=member.role,
                user_name=current_user.full_name,
                note=payload.note,
            )
        )
        db.flush()
    except IntegrityError:
        # Control #34: Atomic race-condition handling on simultaneous double-click approvals
        db.rollback()
        bv = db.query(BriefVersion).filter(BriefVersion.id == brief_id).first()
        stage = compute_brief_approval_stage(bv)
        msg = (
            "Mutually approved — ready for execution."
            if stage == "mutually_approved"
            else (
                "Freelancer approved. Awaiting customer approval."
                if member.role == "freelancer"
                else "Customer approved. Awaiting freelancer approval."
            )
        )
        return {
            **serialize_brief(bv),
            "idempotent_replay": True,
            "message": msg,
            "workflow_disclaimer": "Approval records scope alignment inside BriefReady and is not a legally binding contract.",
        }

    approvals = db.query(BriefApproval).filter(BriefApproval.brief_version_id == bv.id).all()
    approved_roles = {a.user_role for a in approvals}

    if {"freelancer", "customer"}.issubset(approved_roles):
        # Mark prior approved versions as superseded (still preserved in DB!)
        prior = (
            db.query(BriefVersion)
            .filter(BriefVersion.project_id == project.id, BriefVersion.status == "approved", BriefVersion.id != bv.id)
            .all()
        )
        for p in prior:
            p.status = "superseded"
        bv.status = "approved"
        if project.status in {"awaiting_clarification", "under_review"}:
            project.status = "approved"
        msg = "Mutually approved — ready for execution."
    else:
        bv.status = "under_review"
        if project.status == "awaiting_clarification":
            project.status = "under_review"
        msg = (
            "Freelancer approved. Awaiting customer approval."
            if member.role == "freelancer"
            else "Customer approved. Awaiting freelancer approval."
        )

    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="brief_approved",
        title=f"Brief v{bv.version_number} approved by {current_user.full_name}",
        message=f"{current_user.full_name} ({member.role}) approved {bv.label}. {msg}",
    )
    log_audit(
        db,
        "brief_approved",
        "brief_version",
        bv.id,
        project_id=project.id,
        user_id=current_user.id,
        details={
            "version": bv.version_number,
            "role": member.role,
            "new_status": bv.status,
            "content_hash": bv.content_hash,
        },
    )
    db.commit()
    db.refresh(bv)
    try:
        from app.ai.agents.briefdna_engine import sync_project_graph
        sync_project_graph(db, project.id)
        db.commit()
    except Exception:
        db.rollback()
    event_bus.publish(project.id, "brief_approved", {"version": bv.version_number, "status": bv.status, "by_role": member.role})
    return {
        **serialize_brief(bv),
        "idempotent_replay": False,
        "message": msg,
        "workflow_disclaimer": "Approval records scope alignment inside BriefReady and is not a legally binding contract.",
    }
