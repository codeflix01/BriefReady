"""BriefReady FastAPI Main Entrypoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from urllib.parse import urlparse

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

logger = logging.getLogger("briefready")

from app.ai.adaption_client import adaption_client
from app.ai.models.neural_models import EMBEDDING_DIM, embedding_engine, nli_engine
from app.ai.providers.llm_provider import llm_provider
from app.config import get_settings
from app.database import check_db_health, init_db
from app.security.auth import redact_secrets
from app.routers import (
    alignai_router,
    analyse_router,
    auth_router,
    briefdna_router,
    briefs_router,
    demo_router,
    doneproof_router,
    execution_router,
    invitations_router,
    projects_router,
    simulator_router,
)

settings = get_settings()


def validate_production_secrets() -> None:
    """Section 14: Reject insecure default dev SECRET_KEY in production mode."""
    cfg = get_settings()
    if cfg.app_env.lower() == "production":
        if not cfg.secret_key or len(cfg.secret_key) < 32 or cfg.secret_key.startswith("dev-only-"):
            raise RuntimeError(
                "Insecure SECRET_KEY detected in production mode! Set a strong >=32-byte random SECRET_KEY."
            )
        if cfg.is_loopback_url(cfg.frontend_url):
            logger.warning(
                "FRONTEND_URL is set to a loopback URL (%s) in production mode. "
                "Set FRONTEND_URL to your deployed HTTPS frontend domain so invitation links always resolve publicly.",
                cfg.frontend_url,
            )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_production_secrets()
    init_db()
    yield


app = FastAPI(
    title="BriefReady API",
    description="AI-Powered Project Requirement Intelligence and Freelancer–Customer Collaboration Platform",
    version=settings.app_version,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.dev_cors_origin_regex,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Origin", "X-Requested-With", "Cache-Control"],
    expose_headers=["X-Correlation-Id"],
)


def _is_trusted_csrf_origin(origin_or_referer: str) -> bool:
    if not origin_or_referer:
        return True
    parsed = urlparse(origin_or_referer.strip())
    if not parsed.scheme or not parsed.netloc:
        return False
    candidate = f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
    cfg = get_settings()
    if candidate in cfg.cors_origin_list:
        return True
    dev_rx = cfg.dev_cors_origin_regex
    if dev_rx:
        import re

        if re.match(dev_rx, candidate):
            return True
    return False


@app.middleware("http")
async def security_and_csrf_middleware(request: Request, call_next):
    # Enforce Origin/Referer CSRF check when state-changing requests authenticate via cookie without Bearer header
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        has_cookie = bool(request.cookies.get("briefready_session"))
        has_bearer = request.headers.get("authorization", "").lower().startswith("bearer ")
        if has_cookie and not has_bearer:
            origin = (request.headers.get("origin") or request.headers.get("referer") or "").strip()
            if origin and not _is_trusted_csrf_origin(origin):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Cross-site state-changing request rejected by CSRF Origin protection."},
                )

    try:
        response = await call_next(request)
    except Exception as exc:
        logger.error("Unhandled request error on %s: %s", request.url.path, redact_secrets(str(exc)))
        raise

    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response

app.include_router(auth_router.router)
app.include_router(analyse_router.router)
app.include_router(projects_router.router)
app.include_router(invitations_router.router)
app.include_router(briefs_router.router)
app.include_router(execution_router.router)
app.include_router(alignai_router.router)
app.include_router(briefdna_router.router)
app.include_router(simulator_router.router)
app.include_router(doneproof_router.router)
app.include_router(demo_router.router)


@app.get("/api/health", tags=["System"])
def health():
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
    }


@app.get("/api/ready", tags=["System"])
async def ready():
    db_ok = check_db_health()
    ai_status = await llm_provider.health_check()
    try:
        import rapidocr_onnxruntime  # noqa: F401
        ocr_ready = True
    except Exception:
        ocr_ready = False
    try:
        import faster_whisper  # noqa: F401
        whisper_ready = True
    except Exception:
        whisper_ready = False
    import os
    smtp_configured = bool(
        os.getenv("SMTP_HOST", "").strip()
        and os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "")).strip()
    )
    active_prov = ai_status.get("active_provider")
    active_mod = ai_status.get("active_model")
    disable_local_neural = os.getenv("BRIEFREADY_DISABLE_NEURAL_MODELS", "").lower() in {"1", "true", "yes"}
    has_gemini_key = bool((settings.gemini_api_key or "").strip())
    gemini_mm_model = (llm_provider._resolved_gemini_model or "gemini-flash-latest").removeprefix("models/")

    # Multimodal Vision, Vision OCR & Audio stay independently powered by GEMINI_API_KEY even when text LLM is Groq!
    if active_prov == "gemini" or has_gemini_key:
        vision_model_label = f"gemini/{gemini_mm_model}"
        audio_ready = True
        audio_engine_label = (
            f"gemini/{gemini_mm_model} (hosted multimodal)"
            if disable_local_neural or not whisper_ready
            else "faster-whisper (local)"
        )
        effective_ocr_ready = True
        effective_ocr_engine = (
            f"gemini/{gemini_mm_model} (hosted Vision OCR)"
            if disable_local_neural or not ocr_ready
            else "rapidocr-onnxruntime"
        )
    elif active_prov == "ollama":
        vision_model_label = f"ollama/{active_mod or settings.ollama_model}"
        audio_ready = whisper_ready and not disable_local_neural
        audio_engine_label = "faster-whisper (local)" if audio_ready else "unavailable"
        effective_ocr_ready = ocr_ready and not disable_local_neural
        effective_ocr_engine = "rapidocr-onnxruntime" if effective_ocr_ready else "unavailable"
    else:
        vision_model_label = "unavailable"
        audio_ready = whisper_ready and not disable_local_neural
        audio_engine_label = "faster-whisper (local)" if audio_ready else "unavailable"
        effective_ocr_ready = ocr_ready and not disable_local_neural
        effective_ocr_engine = "rapidocr-onnxruntime" if effective_ocr_ready else "unavailable"

    # Real runtime container memory telemetry (Linux /proc/self/status & cgroup v2)
    runtime_mem: dict[str, float | None] = {"rss_mb": None, "cgroup_memory_mb": None}
    try:
        if os.path.exists("/proc/self/status"):
            with open("/proc/self/status", "r", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        runtime_mem["rss_mb"] = round(int(line.split()[1]) / 1024.0, 1)
                        break
        for cg_path in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
            if os.path.exists(cg_path):
                with open(cg_path, "r", encoding="utf-8") as fh:
                    raw_val = fh.read().strip()
                    if raw_val.isdigit():
                        runtime_mem["cgroup_memory_mb"] = round(int(raw_val) / (1024.0 * 1024.0), 1)
                        break
    except Exception:
        pass

    return {
        "status": "ready" if db_ok else "degraded",
        "version": settings.app_version,
        "database": "connected" if db_ok else "error",
        "public_frontend_configured": not settings.is_loopback_url(settings.frontend_url),
        "runtime_memory": runtime_mem,
        "ai_provider": ai_status,
        "neural_models": {
            "embedding_model": embedding_engine.model_name,
            "embedding_dim": EMBEDDING_DIM,
            "embedding_is_neural": embedding_engine.is_neural,
            "nli_model": nli_engine.model_name,
            "nli_is_neural": nli_engine.is_neural,
        },
        "ocr": {"ready": effective_ocr_ready, "engine": effective_ocr_engine},
        "multimodal": {
            "ocr_ready": effective_ocr_ready,
            "whisper_audio_ready": audio_ready,
            "whisper_engine": audio_engine_label,
            "vision_model": vision_model_label,
            "url_extraction_ssrf_protected": True,
        },
        "email_otp_delivery": {
            "configured": smtp_configured,
            "mode": "smtp_live" if smtp_configured else "smtp_not_configured",
        },
        "alignai": {"enabled": True, "modules": ["expectation_twin", "ai_scope_mediator"]},
        "round3_modules": {
            "briefdna": True,
            "scope_simulator": True,
            "doneproof": True,
            "remote_browser_worker_configured": bool(settings.browser_worker_url.strip()),
        },
        "adaption_ai": adaption_client.status(),
    }


@app.get("/api/adaption/status", tags=["System"])
def adaption_status():
    return adaption_client.status()
