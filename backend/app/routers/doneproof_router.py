"""DoneProof Router — Acceptance Criteria, Delivery Evidence, Real Browser Verification & Human Final Acceptance."""

from __future__ import annotations

import hashlib
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.briefdna_engine import sync_project_graph
from app.ai.agents.document_agent import extract_multimodal_source_async
from app.ai.agents.doneproof_engine import (
    browser_verifier_status,
    classify_criterion,
    execute_verification_run,
    generate_acceptance_criteria_from_brief,
)
from app.database import get_db
from app.models.entities import (
    AcceptanceCriterion,
    BriefVersion,
    DeliveryEvidence,
    Project,
    ProjectAcceptance,
    User,
    VerificationResult,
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
    is_proposal: bool = True


class VerifyRunRequest(BaseModel):
    target_url: Optional[str] = Field(default=None, max_length=2048)


class FinalAcceptanceRequest(BaseModel):
    decision: str = Field(..., pattern="^(accepted|revisions_requested)$")
    notes: str = Field(default="", max_length=2000)
    verification_run_id: Optional[str] = None
    unverified_acknowledged: bool = False


def _serialize_criterion(ac: AcceptanceCriterion) -> dict:
    return {
        "id": ac.id,
        "criterion_code": ac.criterion_code,
        "requirement_id": ac.requirement_id,
        "brief_version_id": ac.brief_version_id,
        "title": ac.title,
        "expected_behavior": ac.expected_behavior,
        "category": ac.category,
        "verification_method": ac.verification_method,
        "required_evidence": ac.required_evidence,
        "structured_spec": ac.structured_spec_json or {},
        "is_approved_baseline": ac.is_approved_baseline,
        "is_proposal": ac.is_proposal,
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


def _serialize_run(run: VerificationRun, crit_map: dict[str, AcceptanceCriterion]) -> dict:
    return {
        "id": run.id,
        "brief_version_id": run.brief_version_id,
        "target_url": run.target_url,
        "status": run.status,
        "browser_engine_used": run.browser_engine_used,
        "summary": run.summary_json or {},
        "limitations": run.limitations_json or [],
        "duration_ms": run.duration_ms,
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
    return {
        "project_id": project.id,
        "viewer_role": member.role,
        "browser_runtime": browser_verifier_status(),
        "criteria": [_serialize_criterion(c) for c in criteria],
        "evidence": [_serialize_evidence(e) for e in evidences],
        "latest_run": _serialize_run(runs[0], crit_map) if runs else None,
        "run_history": [
            {
                "id": r.id,
                "target_url": r.target_url,
                "browser_engine_used": r.browser_engine_used,
                "summary": r.summary_json or {},
                "duration_ms": r.duration_ms,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in runs
        ],
        "acceptances": [
            {
                "id": a.id,
                "decision": a.decision,
                "accepted_by_name": a.accepted_by_name,
                "accepted_by_role": a.accepted_by_role,
                "notes": a.notes,
                "unverified_acknowledged": a.unverified_acknowledged,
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
    criteria = generate_acceptance_criteria_from_brief(db, project)
    sync_project_graph(db, project.id)
    return {"ok": True, "count": len(criteria), "criteria": [_serialize_criterion(c) for c in criteria]}


@router.post("/projects/{project_id}/doneproof/criteria", status_code=status.HTTP_201_CREATED)
def add_criterion(
    project_id: str,
    payload: CriterionCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    existing_count = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).count()
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    from types import SimpleNamespace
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
        brief_version_id=latest_brief.id if latest_brief else None,
        requirement_id=payload.requirement_id,
        criterion_code=f"AC-{existing_count + 1:03d}",
        title=payload.title.strip(),
        expected_behavior=payload.expected_behavior.strip(),
        category=payload.category,
        verification_method=payload.verification_method,
        required_evidence=payload.required_evidence.strip() or inferred["required_evidence"],
        structured_spec_json=inferred["structured_spec"],
        is_approved_baseline=not payload.is_proposal,
        is_proposal=payload.is_proposal,
    )
    db.add(ac)
    db.commit()
    db.refresh(ac)
    sync_project_graph(db, project.id)
    return _serialize_criterion(ac)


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
        safe_name = validate_upload(file.filename or "evidence.txt", len(raw))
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
        allow_test = False
        import os
        if os.getenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "").lower() in {"1", "true", "yes"} and os.getenv("APP_ENV", "development").lower() != "production":
            allow_test = True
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
    run = execute_verification_run(db, project, triggered_by_id=current_user.id, target_url=clean_target_url)
    criteria = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).all()
    crit_map = {c.id: c for c in criteria}
    log_audit(db, "doneproof_verification_run", "verification_run", run.id, project_id=project.id, user_id=current_user.id, details=run.summary_json)
    db.commit()
    sync_project_graph(db, project.id)
    event_bus.publish(project.id, "doneproof_verified", {"run_id": run.id})
    return _serialize_run(run, crit_map)


@router.get("/projects/{project_id}/doneproof/report")
def get_doneproof_report(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    criteria = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).order_by(AcceptanceCriterion.criterion_code.asc()).all()
    crit_map = {c.id: c for c in criteria}
    latest_run = db.query(VerificationRun).filter(VerificationRun.project_id == project.id).order_by(VerificationRun.created_at.desc()).first()
    evidences = db.query(DeliveryEvidence).filter(DeliveryEvidence.project_id == project.id).all()
    acceptances = db.query(ProjectAcceptance).filter(ProjectAcceptance.project_id == project.id).order_by(ProjectAcceptance.created_at.desc()).all()

    md_lines = [
        f"# DoneProof Delivery Verification Report — {project.title}",
        f"- **Approved Brief Version:** {latest_brief.label if latest_brief else 'None'} ({latest_brief.status if latest_brief else 'n/a'})",
        f"- **Verification Engine:** {latest_run.browser_engine_used if latest_run else 'Not run yet'}",
        f"- **Target URL:** {latest_run.target_url if (latest_run and latest_run.target_url) else 'None'}",
        "",
        "## Criterion-Level Results",
    ]
    if latest_run:
        for res in latest_run.results:
            c = crit_map.get(res.criterion_id)
            md_lines.append(f"- **{(c.criterion_code + ': ' + c.title) if c else res.criterion_id}** — `[{res.status.upper()}]` ({res.verification_method})")
            md_lines.append(f"  - Observed: {res.observed_result}")
            if res.corrective_action:
                md_lines.append(f"  - Action: {res.corrective_action}")
    else:
        md_lines.append("- No verification run executed yet.")

    md_lines.extend(["", "## Final Human Acceptance Records"])
    if acceptances:
        for a in acceptances:
            md_lines.append(f"- **{a.decision.upper()}** by {a.accepted_by_name} ({a.accepted_by_role}) at {a.created_at.isoformat()} — {a.notes or 'No notes'}")
    else:
        md_lines.append("- Pending explicit human confirmation.")

    return {
        "project_id": project.id,
        "project_title": project.title,
        "brief_version": latest_brief.label if latest_brief else None,
        "latest_run": _serialize_run(latest_run, crit_map) if latest_run else None,
        "evidence_count": len(evidences),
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
    """Explicit authorized human final project acceptance — NEVER triggered automatically by AI!"""
    project, member = require_project_membership(db, project_id, current_user)
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    run_id = payload.verification_run_id
    run = (
        db.query(VerificationRun).filter(VerificationRun.id == run_id, VerificationRun.project_id == project.id).first()
        if run_id
        else db.query(VerificationRun).filter(VerificationRun.project_id == project.id).order_by(VerificationRun.created_at.desc()).first()
    )
    if payload.decision == "accepted" and run:
        failed_n = int((run.summary_json or {}).get("failed", 0))
        if failed_n > 0 and not payload.unverified_acknowledged:
            raise HTTPException(
                status_code=409,
                detail=f"{failed_n} criterion check(s) failed in the latest DoneProof run. Fix them or explicitly check 'Acknowledge unverified/failed items' before accepting.",
            )

    rec = ProjectAcceptance(
        project_id=project.id,
        brief_version_id=latest_brief.id if latest_brief else None,
        verification_run_id=run.id if run else None,
        accepted_by_id=current_user.id,
        accepted_by_role=member.role,
        accepted_by_name=current_user.full_name,
        decision=payload.decision,
        notes=payload.notes.strip(),
        unverified_acknowledged=payload.unverified_acknowledged,
        content_hash=content_sha256(f"{project.id}|{latest_brief.content_hash if latest_brief else ''}|{run.id if run else ''}|{payload.decision}"),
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
    log_audit(db, "project_final_acceptance", "project_acceptance", rec.id, project_id=project.id, user_id=current_user.id, details={"decision": payload.decision, "role": member.role})
    db.commit()
    db.refresh(rec)
    return {
        "id": rec.id,
        "decision": rec.decision,
        "accepted_by_name": rec.accepted_by_name,
        "accepted_by_role": rec.accepted_by_role,
        "notes": rec.notes,
        "project_status": project.status,
        "created_at": rec.created_at.isoformat(),
    }
