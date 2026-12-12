"""Instant AI Project Review router (Workflow A — NO registration or login required)."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile, status

from app.ai.agents.document_agent import extract_multimodal_source_async
from app.ai.agents.nlp_category_agent import load_knowledge_base
from app.ai.orchestrator import orchestrator
from app.config import get_settings
from app.schemas.contracts import (
    AnalyseClarifyRequest,
    AnalyseRequest,
    AnalysisResultOut,
)
from app.security.auth import ALLOWED_AUDIO_EXTENSIONS, rate_limiter, validate_upload

router = APIRouter(prefix="/api", tags=["Instant Analysis (Workflow A)"])


@router.get("/categories")
def list_categories():
    kb = load_knowledge_base()
    return [
        {"slug": slug, "label": item.get("label", slug.replace("_", " ").title())}
        for slug, item in kb.items()
    ]


@router.post("/analyse", response_model=AnalysisResultOut)
async def analyse_guest_request(payload: AnalyseRequest, request: Request):
    """Analyse a pasted project request without requiring registration or login.

    Guest requests are processed transiently and are not permanently stored.
    """
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"analyse:{client_ip}", limit=settings.rate_limit_per_minute)

    text = payload.request_text
    if not text or not text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please paste a project request before running analysis.",
        )
    if len(text) > settings.max_request_chars:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Request exceeds maximum allowed length of {settings.max_request_chars:,} characters.",
        )

    return await orchestrator.run_analysis(
        request_text=text,
        explicit_category=payload.project_category,
        project_title=payload.project_title,
    )


@router.post("/analyse/clarify", response_model=AnalysisResultOut)
async def clarify_guest_request(payload: AnalyseClarifyRequest, request: Request):
    """Re-run analysis incorporating user answers to clarification questions (guest mode)."""
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"analyse:{client_ip}", limit=settings.rate_limit_per_minute)

    if not payload.original_request.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Original request is required.")

    return await orchestrator.run_analysis(
        request_text=payload.original_request,
        explicit_category=payload.project_category,
        project_title=payload.project_title,
        clarifications=payload.clarifications,
    )


@router.post("/analyse/extract-source")
async def extract_guest_supporting_source(
    request: Request,
    title: str = Form(default=""),
    content_text: Optional[str] = Form(default=None),
    source_url: Optional[str] = Form(default=None),
    source_kind: Optional[str] = Form(default=None),
    audio_consent: bool = Form(default=False),
    allow_vision: bool = Form(default=True),
    file: Optional[UploadFile] = File(default=None),
):
    """Transient multimodal extraction for Standalone Guest Workflow A (NO database storage)."""
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    rate_limiter.check(f"extract:{client_ip}", limit=settings.rate_limit_per_minute)

    safe_name: Optional[str] = None
    raw_bytes: Optional[bytes] = None
    if file is not None:
        raw_bytes = await file.read()
        safe_name = validate_upload(file.filename or "upload.txt", len(raw_bytes), raw_bytes=raw_bytes)
        ext = "." + safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else ""
        if ext in ALLOWED_AUDIO_EXTENSIONS and not audio_consent:
            raise HTTPException(
                status_code=400,
                detail="Please confirm recording consent before transcribing audio.",
            )

    if file is None and not (source_url and source_url.strip()) and not (content_text and content_text.strip()):
        raise HTTPException(
            status_code=400,
            detail="Provide a file, public website URL, or supporting text.",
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
        raise HTTPException(status_code=400, detail="; ".join(extracted.warnings) or "Could not extract source.")

    return {
        "title": title.strip() or safe_name or extracted.source_url or "Supporting Material",
        "filename": safe_name or extracted.source_url,
        "source_type": extracted.source_type,
        "extraction_status": extracted.extraction_status,
        "extraction_warnings": extracted.warnings,
        "page_count": extracted.page_count,
        "content_text": extracted.content_text,
        "vision_summary": extracted.vision_summary,
        "vision_model_used": extracted.vision_model_used,
        "audio_timestamps": extracted.audio_timestamps,
        "source_url": extracted.source_url,
        "transient_notice": "Guest supporting material is processed transiently and is not permanently stored.",
    }
