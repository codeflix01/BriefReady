"""DoneProof Router: Acceptance Criteria Derivation, Verification Runs, Waivers & Final Acceptance."""

from __future__ import annotations

import hashlib
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.document_agent import extract_multimodal_source_async
from app.ai.agents.doneproof_engine import (
    derive_acceptance_criteria_from_approved_brief,
    propose_waiver,
    record_criterion_human_review,
    respond_to_waiver,
    run_doneproof_verification,
    serialize_doneproof_state,
    submit_project_acceptance,
)
from app.database import get_db
from app.models.entities import DeliveryEvidence, User
from app.security.auth import (
    content_sha256,
    get_current_user,
    log_audit,
    require_project_membership,
    validate_upload,
)

router = APIRouter(prefix="/api", tags=["DoneProof"])


class DeriveCriteriaRequest(BaseModel):
    force_regenerate: bool = False


class RunVerificationRequest(BaseModel):
    target_url: Optional[str] = Field(default=None, max_length=1024)
    evidence_id: Optional[str] = None


class HumanReviewRequest(BaseModel):
    action: str = Field(pattern="^(approve|flag_issue)$")
    note: str = Field(default="", max_length=1000)


class ProposeWaiverRequest(BaseModel):
    criterion_id: str
    verification_run_id: str
    reason: str = Field(min_length=4, max_length=1000)


class RespondWaiverRequest(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")


class FinalAcceptanceRequest(BaseModel):
    verification_run_id: str
    customer_decision: str = Field(pattern="^(accepted|changes_requested)$")
    decision_note: str = Field(default="", max_length=2000)


@router.get("/projects/{project_id}/doneproof")
def get_doneproof_state(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    return serialize_doneproof_state(db, project)


@router.post("/projects/{project_id}/doneproof/derive")
def derive_criteria(
    project_id: str,
    payload: DeriveCriteriaRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    derive_acceptance_criteria_from_approved_brief(db, project, force_regenerate=payload.force_regenerate)
    db.commit()
    return serialize_doneproof_state(db, project)


@router.post("/projects/{project_id}/doneproof/evidence")
async def upload_delivery_evidence(
    project_id: str,
    criterion_id: Optional[str] = Form(default=None),
    evidence_note: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    raw_bytes: Optional[bytes] = None
    safe_name: Optional[str] = None
    extracted_text = (evidence_note or "").strip()
    file_hash: Optional[str] = None
    ev_type = "commit_note"

    if file is not None:
        raw_bytes = await file.read()
        safe_name = validate_upload(file.filename or "evidence.txt", len(raw_bytes), content=raw_bytes)
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
        res = await extract_multimodal_source_async(filename=safe_name, raw_bytes=raw_bytes)
        extracted_text = ((extracted_text + "\n" + (res.content_text or "")).strip())[:15000]
        ev_type = "uploaded_file"
    elif not extracted_text:
        raise HTTPException(status_code=400, detail="Provide a delivery file or descriptive verification note.")
    else:
        file_hash = content_sha256(extracted_text)

    ev = DeliveryEvidence(
        project_id=project.id,
        criterion_id=criterion_id or None,
        submitted_by_id=current_user.id,
        evidence_type=ev_type,
        filename=safe_name,
        file_sha256=file_hash,
        extracted_text=extracted_text,
    )
    db.add(ev)
    log_audit(db, "doneproof_evidence_uploaded", "delivery_evidence", ev.id, project_id=project.id, user_id=current_user.id)
    db.commit()
    db.refresh(ev)
    return {
        "id": ev.id,
        "evidence_type": ev.evidence_type,
        "filename": ev.filename,
        "file_sha256": ev.file_sha256,
        "preview": ev.extracted_text[:200],
    }


@router.post("/projects/{project_id}/doneproof/verify")
async def run_verification(
    project_id: str,
    payload: RunVerificationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    return await run_doneproof_verification(
        db,
        project,
        current_user,
        target_url=payload.target_url,
        evidence_id=payload.evidence_id,
    )


@router.post("/projects/{project_id}/doneproof/criteria/{criterion_id}/review")
def review_criterion(
    project_id: str,
    criterion_id: str,
    payload: HumanReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    record_criterion_human_review(
        db, project, criterion_id, payload.action, payload.note, current_user, member.role
    )
    return serialize_doneproof_state(db, project)


@router.post("/projects/{project_id}/doneproof/waivers")
def create_waiver_proposal(
    project_id: str,
    payload: ProposeWaiverRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    propose_waiver(
        db,
        project,
        payload.criterion_id,
        payload.verification_run_id,
        payload.reason,
        current_user,
        member.role,
    )
    return serialize_doneproof_state(db, project)


@router.post("/projects/{project_id}/doneproof/waivers/{waiver_id}/respond")
def respond_waiver(
    project_id: str,
    waiver_id: str,
    payload: RespondWaiverRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    respond_to_waiver(db, project, waiver_id, payload.decision, current_user, member.role)
    return serialize_doneproof_state(db, project)


@router.post("/projects/{project_id}/doneproof/accept")
def accept_project_delivery(
    project_id: str,
    payload: FinalAcceptanceRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="customer")
    submit_project_acceptance(
        db,
        project,
        verification_run_id=payload.verification_run_id,
        customer_decision=payload.customer_decision,
        decision_note=payload.decision_note,
        user=current_user,
    )
    return serialize_doneproof_state(db, project)
