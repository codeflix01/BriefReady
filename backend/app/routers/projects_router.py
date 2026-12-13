"""Projects, Sources, Requirements, Clarification Questions, Readiness, SSE & BriefAI Assistant router."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.agents.assistant_agent import answer_project_question
from app.ai.agents.document_agent import (
    chunk_text,
    extract_document,
    extract_multimodal_source_async,
)
from app.ai.retrieval.rag_engine import index_project_record
from app.database import get_db
from app.models.entities import (
    AnalysisRun,
    AuditLog,
    BriefVersion,
    ChangeRequest,
    ClarificationAnswer,
    ClarificationQuestion,
    Milestone,
    Project,
    ProjectEmbedding,
    ProjectMember,
    Requirement,
    SourceChunk,
    SourceDocument,
    Task,
    User,
)
from app.schemas.contracts import (
    AssistantQueryRequest,
    ProjectCreateRequest,
    ProjectUpdateRequest,
    QuestionAnswerRequest,
    RequirementUpdateRequest,
)
from app.security.auth import (
    ALLOWED_AUDIO_EXTENSIONS,
    get_current_user,
    log_audit,
    require_project_membership,
    validate_upload,
)
from app.services.project_service import (
    compute_project_journey,
    compute_project_progress,
    event_bus,
    notify_project_members,
    run_and_persist_project_analysis,
    serialize_brief,
    serialize_requirement,
)

router = APIRouter(prefix="/api", tags=["Projects & Requirements"])


def _project_summary(db: Session, project: Project, member_role: str) -> dict[str, Any]:
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    open_qs = (
        db.query(ClarificationQuestion)
        .filter(ClarificationQuestion.project_id == project.id, ClarificationQuestion.status == "open")
        .count()
    )
    pending_changes = (
        db.query(ChangeRequest)
        .filter(ChangeRequest.project_id == project.id, ChangeRequest.status == "pending_review")
        .count()
    )
    progress = compute_project_progress(db, project.id, viewer_role=member_role)
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    members = db.query(ProjectMember).filter(ProjectMember.project_id == project.id).all()
    return {
        "id": project.id,
        "title": project.title,
        "category": project.category,
        "customer_name": project.customer_name,
        "customer_email": project.customer_email if member_role == "freelancer" else None,
        "status": project.status,
        "my_role": member_role,
        "readiness_score": project.readiness_score,
        "execution_progress_pct": progress["execution_progress_pct"],
        "expected_delivery": project.expected_delivery,
        "confirmed_count": sum(1 for r in reqs if r.status == "confirmed"),
        "unclear_count": sum(1 for r in reqs if r.status == "unclear"),
        "open_questions_count": open_qs,
        "pending_changes_count": pending_changes,
        "latest_brief_status": latest_brief.status if latest_brief else None,
        "latest_brief_version": latest_brief.version_number if latest_brief else 0,
        "customer_joined": any(m.role == "customer" for m in members),
        "created_at": project.created_at.isoformat() if project.created_at else None,
        "updated_at": project.updated_at.isoformat() if project.updated_at else None,
    }


@router.get("/dashboard/overview")
def dashboard_overview(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return real database-derived statistics for the authenticated user."""
    memberships_q = db.query(ProjectMember).filter(ProjectMember.user_id == current_user.id)
    if current_user.role == "customer":
        memberships_q = memberships_q.filter(ProjectMember.role == "customer")
    memberships = memberships_q.all()
    proj_ids = [m.project_id for m in memberships]
    role_map = {m.project_id: m.role for m in memberships}
    projects = db.query(Project).filter(Project.id.in_(proj_ids)).order_by(Project.updated_at.desc()).all() if proj_ids else []

    counts = {
        "total_projects": len(projects),
        "awaiting_clarification": sum(1 for p in projects if p.status == "awaiting_clarification"),
        "under_review": sum(1 for p in projects if p.status == "under_review"),
        "approved_projects": sum(1 for p in projects if p.status == "approved"),
        "active_projects": sum(1 for p in projects if p.status == "active"),
        "completed_projects": sum(1 for p in projects if p.status == "completed"),
        "pending_customer_responses": 0,
    }
    if proj_ids:
        counts["pending_customer_responses"] = (
            db.query(ClarificationQuestion)
            .filter(ClarificationQuestion.project_id.in_(proj_ids), ClarificationQuestion.status == "open")
            .count()
        )

    summaries = [_project_summary(db, p, role_map[p.id]) for p in projects]
    return {"stats": counts, "projects": summaries}


@router.get("/projects")
def list_projects(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    memberships_q = db.query(ProjectMember).filter(ProjectMember.user_id == current_user.id)
    if current_user.role == "customer":
        memberships_q = memberships_q.filter(ProjectMember.role == "customer")
    memberships = memberships_q.all()
    role_map = {m.project_id: m.role for m in memberships}
    proj_ids = list(role_map.keys())
    if not proj_ids:
        return []
    projects = db.query(Project).filter(Project.id.in_(proj_ids)).order_by(Project.updated_at.desc()).all()
    return [_project_summary(db, p, role_map[p.id]) for p in projects]


@router.post("/projects", status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role == "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customers cannot create freelancer projects. Open an invited project instead.",
        )
    project = Project(
        owner_id=current_user.id,
        title=payload.title.strip(),
        category=payload.category,
        customer_name=payload.customer_name.strip(),
        customer_email=payload.customer_email.lower().strip() if payload.customer_email else None,
        status="awaiting_clarification",
        expected_delivery=payload.expected_delivery,
    )
    db.add(project)
    db.flush()

    db.add(ProjectMember(project_id=project.id, user_id=current_user.id, role="freelancer"))

    src = SourceDocument(
        project_id=project.id,
        source_code="SRC-001",
        source_type="pasted_text",
        title="Initial Customer Request",
        content_text=payload.initial_request,
        extraction_status="ok",
        page_count=1,
        visibility="shared",
        uploaded_by_id=current_user.id,
    )
    db.add(src)
    db.flush()

    for idx, ch in enumerate(chunk_text(payload.initial_request, page_number=1)):
        chunk_row = SourceChunk(
            project_id=project.id,
            source_id=src.id,
            chunk_index=idx,
            page_number=ch.page_number,
            char_start=ch.char_start,
            char_end=ch.char_end,
            content=ch.content,
            visibility="shared",
        )
        db.add(chunk_row)
        db.flush()
        index_project_record(db, project.id, "source_chunk", chunk_row.id, ch.content, visibility="shared")

    log_audit(db, "project_created", "project", project.id, project_id=project.id, user_id=current_user.id)
    db.commit()
    db.refresh(project)

    analysis_result = None
    if payload.analyse_immediately:
        analysis_result = await run_and_persist_project_analysis(
            db, project, triggered_by=current_user, viewer_role="freelancer"
        )
        db.refresh(project)

    return {
        "project": _project_summary(db, project, "freelancer"),
        "analysis": analysis_result.model_dump() if analysis_result else None,
    }


@router.get("/projects/{project_id}")
def get_project_detail(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    is_freelancer = member.role == "freelancer"

    sources_q = db.query(SourceDocument).filter(SourceDocument.project_id == project.id)
    if not is_freelancer:
        sources_q = sources_q.filter(SourceDocument.visibility == "shared")
    sources = sources_q.order_by(SourceDocument.created_at.asc()).all()

    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).order_by(Requirement.req_code.asc()).all()
    qs = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).order_by(ClarificationQuestion.question_code.asc()).all()
    briefs = db.query(BriefVersion).filter(BriefVersion.project_id == project.id).order_by(BriefVersion.version_number.desc()).all()
    latest_run = db.query(AnalysisRun).filter(AnalysisRun.project_id == project.id).order_by(AnalysisRun.created_at.desc()).first()
    progress = compute_project_progress(db, project.id, viewer_role=member.role)
    journey = compute_project_journey(db, project, viewer_role=member.role)

    audit_rows = (
        db.query(AuditLog)
        .filter(AuditLog.project_id == project.id)
        .order_by(AuditLog.created_at.desc())
        .limit(12)
        .all()
    )
    recent_activity = [
        {
            "id": a.id,
            "action": a.action,
            "entity_type": a.entity_type,
            "details": a.details or {},
            "created_at": a.created_at.isoformat() if a.created_at else None,
        }
        for a in audit_rows
        if is_freelancer or a.action not in {"private_note_created", "alignai_private_mediation"}
    ][:8]

    members = (
        db.query(ProjectMember, User)
        .join(User, ProjectMember.user_id == User.id)
        .filter(ProjectMember.project_id == project.id)
        .all()
    )

    return {
        "project": _project_summary(db, project, member.role),
        "members": [
            {"user_id": u.id, "full_name": u.full_name, "email": u.email if is_freelancer or u.id == current_user.id else None, "role": m.role, "joined_at": m.joined_at.isoformat()}
            for m, u in members
        ],
        "sources": [
            {
                "id": s.id,
                "source_code": s.source_code,
                "source_type": s.source_type,
                "title": s.title,
                "filename": s.filename,
                "content_text": s.content_text,
                "extraction_status": s.extraction_status,
                "extraction_warnings": s.extraction_warnings,
                "page_count": s.page_count,
                "visibility": s.visibility,
                "uploaded_by_id": s.uploaded_by_id,
                "created_at": s.created_at.isoformat(),
            }
            for s in sources
        ],
        "requirements": [serialize_requirement(r) for r in reqs],
        "questions": [
            {
                "id": q.id,
                "decision_id": getattr(q, "decision_id", "") or q.id,
                "question_code": q.question_code,
                "question": q.question_text,
                "simple_question": q.simple_question_text,
                "reason": q.reason,
                "dimension": q.dimension,
                "priority": q.priority,
                "priority_justification": getattr(q, "priority_justification", None),
                "affected_deliverables": getattr(q, "affected_deliverables", []) or [],
                "related_requirement_ids": getattr(q, "related_requirement_ids", []) or [],
                "generation_mode": getattr(q, "generation_mode", "deterministic_fallback"),
                "status": q.status,
                "suggested_options": q.suggested_options,
                "answers": [
                    {
                        "id": a.id,
                        "answer_type": a.answer_type,
                        "answer_text": a.answer_text,
                        "answered_by_role": a.answered_by_role,
                        "created_at": a.created_at.isoformat(),
                    }
                    for a in q.answers
                ],
            }
            for q in qs
        ],
        "readiness": project.readiness_breakdown,
        "latest_analysis_run": (
            {
                "id": latest_run.id,
                "correlation_id": latest_run.correlation_id,
                "provider_used": latest_run.provider_used,
                "model_used": latest_run.model_used,
                "processing_mode": latest_run.processing_mode,
                "stage_modes": getattr(latest_run, "stage_modes", {}) or {},
                "critic_summary": getattr(latest_run, "critic_summary", {}) or {},
                "domain_profile": getattr(latest_run, "domain_profile", {}) or {},
                "used_fallback": latest_run.used_fallback,
                "latency_ms": latest_run.latency_ms,
                "stage_logs": latest_run.stage_logs,
                "conflicts": latest_run.conflicts,
                "warnings": latest_run.warnings,
                "created_at": latest_run.created_at.isoformat(),
            }
            if latest_run
            else None
        ),
        "briefs": [serialize_brief(b) for b in briefs],
        "progress": progress,
        "journey": journey,
        "recent_activity": recent_activity,
    }


@router.patch("/projects/{project_id}")
def update_project(
    project_id: str,
    payload: ProjectUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    if payload.title is not None:
        project.title = payload.title.strip()
    if payload.customer_name is not None:
        project.customer_name = payload.customer_name.strip()
    if payload.customer_email is not None:
        project.customer_email = payload.customer_email.lower().strip()
    if payload.category is not None:
        project.category = payload.category
    if payload.status is not None:
        project.status = payload.status
    if payload.expected_delivery is not None:
        project.expected_delivery = payload.expected_delivery
    log_audit(db, "project_updated", "project", project.id, project_id=project.id, user_id=current_user.id)
    db.commit()
    db.refresh(project)
    return _project_summary(db, project, "freelancer")


@router.delete("/projects/{project_id}", status_code=status.HTTP_200_OK)
def delete_project(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    log_audit(db, "project_deleted", "project", project.id, user_id=current_user.id, details={"title": project.title})
    db.delete(project)
    db.commit()
    return {"ok": True, "deleted_project_id": project_id}


@router.get("/projects/{project_id}/sources")
def list_sources(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    q = db.query(SourceDocument).filter(SourceDocument.project_id == project.id)
    if member.role != "freelancer":
        q = q.filter(SourceDocument.visibility == "shared")
    sources = q.order_by(SourceDocument.created_at.asc()).all()
    return [
        {
            "id": s.id,
            "source_code": s.source_code,
            "source_type": s.source_type,
            "title": s.title,
            "filename": s.filename,
            "content_text": s.content_text,
            "extraction_status": s.extraction_status,
            "extraction_warnings": s.extraction_warnings,
            "page_count": s.page_count,
            "visibility": s.visibility,
            "created_at": s.created_at.isoformat(),
        }
        for s in sources
    ]


@router.post("/projects/{project_id}/sources", status_code=status.HTTP_201_CREATED)
async def add_source(
    project_id: str,
    title: str = Form(default=""),
    content_text: Optional[str] = Form(default=None),
    source_url: Optional[str] = Form(default=None),
    source_kind: Optional[str] = Form(default=None),
    audio_consent: bool = Form(default=False),
    allow_vision: bool = Form(default=True),
    visibility: str = Form(default="shared"),
    file: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    if visibility == "freelancer_only" and member.role != "freelancer":
        visibility = "shared"

    existing_codes = [
        s.source_code for s in db.query(SourceDocument).filter(SourceDocument.project_id == project.id).all()
    ]
    max_num = 0
    for code in existing_codes:
        try:
            max_num = max(max_num, int(code.split("-")[-1]))
        except Exception:
            pass
    src_code = f"SRC-{max_num + 1:03d}"

    safe_name: Optional[str] = None
    raw_bytes: Optional[bytes] = None
    if file is not None:
        raw_bytes = await file.read()
        safe_name = validate_upload(file.filename or "document.txt", len(raw_bytes), raw_bytes=raw_bytes)
        ext = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
        if ext in ALLOWED_AUDIO_EXTENSIONS and not audio_consent:
            raise HTTPException(
                status_code=400,
                detail="Please confirm that you have consent to transcribe and process this audio recording before uploading.",
            )

    if file is None and not (source_url and source_url.strip()) and not (content_text and content_text.strip()):
        raise HTTPException(
            status_code=400,
            detail="Provide a supported file (PDF, DOCX, TXT, image, screenshot, audio), a public website URL, or text content.",
        )

    extracted = await extract_multimodal_source_async(
        filename=safe_name,
        raw_bytes=raw_bytes,
        source_kind=source_kind,
        url=source_url,
        text=content_text,
        allow_vision=allow_vision,
    )
    if extracted.extraction_status == "error":
        raise HTTPException(status_code=400, detail="; ".join(extracted.warnings) or "Source extraction failed.")

    resolved_title = (
        title.strip()
        or (safe_name if safe_name else None)
        or (extracted.source_url if extracted.source_url else None)
        or "Additional Supporting Notes"
    )[:200]

    doc = SourceDocument(
        project_id=project.id,
        source_code=src_code,
        source_type=extracted.source_type,
        title=resolved_title,
        filename=safe_name or extracted.source_url,
        content_text=extracted.content_text,
        extraction_status=extracted.extraction_status,
        extraction_warnings=extracted.warnings,
        page_count=extracted.page_count,
        visibility=visibility,
        uploaded_by_id=current_user.id,
    )
    db.add(doc)
    db.flush()

    chunks_to_store = extracted.chunks or chunk_text(extracted.content_text, page_number=1)
    for idx, ch in enumerate(chunks_to_store):
        chunk_row = SourceChunk(
            project_id=project.id,
            source_id=doc.id,
            chunk_index=idx,
            page_number=ch.page_number,
            char_start=ch.char_start,
            char_end=ch.char_end,
            content=ch.content,
            visibility=visibility,
        )
        db.add(chunk_row)
        db.flush()
        index_project_record(
            db,
            project.id,
            "source_chunk",
            chunk_row.id,
            f"[{src_code} | {resolved_title}] {ch.content}",
            visibility=visibility,
        )

    log_audit(
        db,
        "source_added",
        "source_document",
        doc.id,
        project_id=project.id,
        user_id=current_user.id,
        details={
            "source_code": src_code,
            "source_type": doc.source_type,
            "title": doc.title,
            "extraction_status": doc.extraction_status,
        },
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="source_added",
        title=f"Supporting material added on {project.title}",
        message=f"{current_user.full_name} added {src_code} ({doc.source_type}): {doc.title}.",
    )
    db.commit()
    db.refresh(doc)
    detected_cross_conflicts: list[dict[str, Any]] = []
    try:
        from app.ai.agents.briefdna_engine import detect_cross_document_conflicts, sync_project_graph
        new_conflicts = detect_cross_document_conflicts(db, project.id, new_source=doc)
        sync_project_graph(db, project.id)
        db.commit()
        detected_cross_conflicts = [
            {
                "id": c.id,
                "conflict_type": c.conflict_type,
                "severity": c.severity,
                "explanation": c.explanation,
                "old_quote": c.old_quote,
                "new_quote": c.new_quote,
                "status": c.status,
            }
            for c in new_conflicts
        ]
    except Exception:
        db.rollback()
    event_bus.publish(
        project.id,
        "source_added",
        {
            "source_id": doc.id,
            "source_code": doc.source_code,
            "cross_document_conflicts": len(detected_cross_conflicts),
        },
    )
    return {
        "id": doc.id,
        "source_code": doc.source_code,
        "source_type": doc.source_type,
        "title": doc.title,
        "filename": doc.filename,
        "content_text": doc.content_text,
        "extraction_status": doc.extraction_status,
        "extraction_warnings": doc.extraction_warnings,
        "page_count": doc.page_count,
        "visibility": doc.visibility,
        "uploaded_by_id": doc.uploaded_by_id,
        "vision_summary": extracted.vision_summary,
        "vision_model_used": extracted.vision_model_used,
        "audio_timestamps": extracted.audio_timestamps,
        "source_url": extracted.source_url,
        "cross_document_conflicts": detected_cross_conflicts,
        "created_at": doc.created_at.isoformat(),
    }


@router.delete("/projects/{project_id}/sources/{source_id}", status_code=status.HTTP_200_OK)
def delete_source(
    project_id: str,
    source_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Remove an uploaded supporting source (Initial Customer Request SRC-001 stays protected)."""
    project, member = require_project_membership(db, project_id, current_user)
    doc = (
        db.query(SourceDocument)
        .filter(SourceDocument.id == source_id, SourceDocument.project_id == project.id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Source document not found.")
    if doc.source_code == "SRC-001":
        raise HTTPException(
            status_code=400,
            detail="The original customer request (SRC-001) is immutable and cannot be removed.",
        )
    if member.role != "freelancer" and doc.uploaded_by_id != current_user.id:
        raise HTTPException(
            status_code=403,
            detail="You can only remove supporting materials that you uploaded.",
        )

    chunk_ids = [c.id for c in db.query(SourceChunk).filter(SourceChunk.source_id == doc.id).all()]
    if chunk_ids:
        db.query(ProjectEmbedding).filter(
            ProjectEmbedding.project_id == project.id,
            ProjectEmbedding.record_type == "source_chunk",
            ProjectEmbedding.record_id.in_(chunk_ids),
        ).delete(synchronize_session=False)

    removed_code = doc.source_code
    removed_title = doc.title
    db.delete(doc)
    log_audit(
        db,
        "source_removed",
        "source_document",
        source_id,
        project_id=project.id,
        user_id=current_user.id,
        details={"source_code": removed_code, "title": removed_title},
    )
    db.commit()
    try:
        from app.ai.agents.briefdna_engine import sync_project_graph
        sync_project_graph(db, project.id)
        db.commit()
    except Exception:
        db.rollback()
    event_bus.publish(project.id, "source_removed", {"source_id": source_id, "source_code": removed_code})
    return {"ok": True, "deleted_source_id": source_id, "source_code": removed_code}


@router.post("/projects/{project_id}/analyse")
async def analyse_project(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    result = await run_and_persist_project_analysis(
        db, project, triggered_by=current_user, viewer_role=member.role
    )
    return result.model_dump()


@router.get("/projects/{project_id}/requirements")
def list_requirements(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).order_by(Requirement.req_code.asc()).all()
    return [serialize_requirement(r) for r in reqs]


@router.patch("/requirements/{requirement_id}")
def update_requirement(
    requirement_id: str,
    payload: RequirementUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    req = db.query(Requirement).filter(Requirement.id == requirement_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Requirement not found.")
    project, member = require_project_membership(db, req.project_id, current_user)

    if payload.title is not None:
        req.title = payload.title.strip()
    if payload.description is not None:
        req.description = payload.description.strip()
    if payload.status is not None:
        req.status = payload.status
    if payload.priority is not None:
        req.priority = payload.priority
    if payload.uncertainty_reason is not None:
        req.uncertainty_reason = payload.uncertainty_reason
    if payload.requires_human_review is not None:
        req.requires_human_review = payload.requires_human_review
    if payload.provenance is not None:
        req.provenance = payload.provenance
    elif member.role == "freelancer":
        req.provenance = "freelancer_decision"
    req.human_corrected = True

    index_project_record(
        db,
        project.id,
        "requirement",
        req.id,
        f"[{req.status.upper()} - HUMAN CORRECTED] {req.title}: {req.description}",
        visibility="shared",
    )
    log_audit(db, "requirement_updated", "requirement", req.id, project_id=project.id, user_id=current_user.id)
    db.commit()
    db.refresh(req)
    try:
        from app.ai.agents.briefdna_engine import sync_project_graph
        sync_project_graph(db, project.id)
        db.commit()
    except Exception:
        db.rollback()
    event_bus.publish(project.id, "requirement_updated", {"requirement_id": req.id, "status": req.status})
    return serialize_requirement(req)


@router.get("/projects/{project_id}/questions")
def list_questions(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    qs = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).order_by(ClarificationQuestion.question_code.asc()).all()
    return [
        {
            "id": q.id,
            "question_code": q.question_code,
            "question": q.question_text,
            "simple_question": q.simple_question_text,
            "reason": q.reason,
            "dimension": q.dimension,
            "priority": q.priority,
            "status": q.status,
            "suggested_options": q.suggested_options,
            "answers": [
                {
                    "id": a.id,
                    "answer_type": a.answer_type,
                    "answer_text": a.answer_text,
                    "answered_by_role": a.answered_by_role,
                    "created_at": a.created_at.isoformat(),
                }
                for a in q.answers
            ],
        }
        for q in qs
    ]


@router.post("/questions/{question_id}/answer")
async def answer_question(
    question_id: str,
    payload: QuestionAnswerRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(ClarificationQuestion).filter(ClarificationQuestion.id == question_id).first()
    if not q:
        raise HTTPException(status_code=404, detail="Clarification question not found.")
    project, member = require_project_membership(db, q.project_id, current_user)

    effective_answer = payload.answer_text.strip()
    if not effective_answer:
        effective_answer = payload.answer_type.replace("_", " ").capitalize()

    # Idempotency guard: prevent duplicate submissions from rapid double-clicks
    latest_ans = (
        db.query(ClarificationAnswer)
        .filter(
            ClarificationAnswer.question_id == q.id,
            ClarificationAnswer.answered_by_id == current_user.id,
        )
        .order_by(ClarificationAnswer.created_at.desc())
        .first()
    )
    is_duplicate_replay = False
    if latest_ans and latest_ans.answer_type == payload.answer_type and latest_ans.answer_text.strip().lower() == effective_answer.lower():
        if latest_ans.created_at:
            ans_dt = latest_ans.created_at if latest_ans.created_at.tzinfo else latest_ans.created_at.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - ans_dt).total_seconds() < 20:
                is_duplicate_replay = True

    if not is_duplicate_replay:
        # Clarification answer becomes a new evidence source record!
        src_count = db.query(SourceDocument).filter(SourceDocument.project_id == project.id).count()
        ans_src = SourceDocument(
            project_id=project.id,
            source_code=f"SRC-{src_count + 1:03d}",
            source_type="clarification_answer",
            title=f"Answer to {q.question_code}",
            content_text=f"Question: {q.question_text}\nAnswer ({member.role}): {effective_answer}",
            extraction_status="ok",
            page_count=1,
            visibility="shared",
            uploaded_by_id=current_user.id,
        )
        db.add(ans_src)
        db.flush()

        ans = ClarificationAnswer(
            question_id=q.id,
            project_id=project.id,
            answered_by_id=current_user.id,
            answered_by_role=member.role,
            answer_type=payload.answer_type,
            answer_text=effective_answer,
            source_document_id=ans_src.id,
        )
        db.add(ans)
        db.flush()

        # Keep uncertain answers ('not_sure', 'decide_later', 'skipped') strictly PENDING — NEVER confirmed!
        if payload.answer_type in {"skipped", "decide_later", "not_sure"}:
            q.status = "pending"
        elif payload.answer_type == "not_applicable":
            q.status = "not_applicable"
        else:
            q.status = "answered"

        index_project_record(
            db,
            project.id,
            "answer",
            ans.id,
            f"Clarification Q: {q.question_text} | A ({member.role}, {payload.answer_type}): {effective_answer}",
            visibility="shared",
        )
        notify_project_members(
            db,
            project.id,
            exclude_user_id=current_user.id,
            kind="clarification_answered",
            title=f"Clarification response on {project.title}",
            message=f"{current_user.full_name} responded to {q.question_code} ({payload.answer_type.replace('_', ' ')}): {effective_answer[:120]}",
        )
        log_audit(
            db,
            "question_answered",
            "clarification_question",
            q.id,
            project_id=project.id,
            user_id=current_user.id,
            details={"question_code": q.question_code, "answer_type": payload.answer_type, "status": q.status},
        )
        db.commit()

    # Phase 2: Optional reanalysis — NEVER lose the already-persisted answer if AI reanalysis fails!
    analysis = None
    analysis_status = "not_requested"
    analysis_error: Optional[str] = None
    if payload.answer_type in {"skipped", "decide_later", "not_sure"}:
        analysis_status = "skipped_uncertain"
    elif payload.rerun_analysis:
        try:
            analysis = await run_and_persist_project_analysis(
                db, project, triggered_by=current_user, viewer_role=member.role
            )
            db.refresh(project)
            analysis_status = "updated"
        except Exception as exc:
            db.rollback()
            db.refresh(project)
            analysis_status = "failed"
            analysis_error = f"Answer was saved, but AI reanalysis failed: {str(exc)[:180]}"

    event_bus.publish(project.id, "question_answered", {"question_id": q.id, "status": q.status, "readiness": project.readiness_score})
    return {
        "question_id": q.id,
        "status": q.status,
        "answer_type": payload.answer_type,
        "answer": effective_answer,
        "answer_saved": True,
        "idempotent_replay": is_duplicate_replay,
        "readiness_score": project.readiness_score,
        "analysis_updated": analysis is not None,
        "analysis_status": analysis_status,
        "analysis_error": analysis_error,
    }


@router.get("/projects/{project_id}/readiness")
def get_readiness(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    return project.readiness_breakdown or {"score": project.readiness_score, "categories": [], "critical_unresolved": []}


@router.post("/projects/{project_id}/assistant")
async def query_assistant(
    project_id: str,
    payload: AssistantQueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """BriefAI Project Assistant — strictly authorized to this project and viewer role."""
    project, member = require_project_membership(db, project_id, current_user)
    return await answer_project_question(db, project, viewer_role=member.role, question=payload.question)


@router.get("/projects/{project_id}/events")
async def project_events_stream(
    project_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Server-Sent Events endpoint for live updates between Freelancer and Customer."""
    project, _ = require_project_membership(db, project_id, current_user)
    queue = event_bus.subscribe(project.id)

    async def generator():
        try:
            yield f"data: {json.dumps({'event': 'connected', 'project_id': project.id})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=20.0)
                    yield f"data: {json.dumps(item)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            event_bus.unsubscribe(project.id, queue)

    return StreamingResponse(generator(), media_type="text/event-stream")
