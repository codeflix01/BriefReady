"""BriefReady FastAPI Main Entrypoint."""

from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

logger = logging.getLogger("briefready")

from app.ai.adaption_client import adaption_client
from app.ai.agents.doneproof_engine import browser_verifier_status
from app.ai.models.neural_models import EMBEDDING_DIM, embedding_engine, nli_engine
from app.ai.providers.llm_provider import llm_provider
from app.config import get_settings
from app.database import check_db_health, init_db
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
from app.security.auth import _decode_jwt_with_rotation, get_client_ip, rate_limiter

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
    description="AI-Powered Project Requirement Intelligence and Freelancer–Customer Collaboration Platform (Team Pookie)",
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

_EXPENSIVE_AI_PATH_RE = re.compile(
    r"^/api/projects/[^/]+/(?:analyse|sources|alignai/perspective|alignai/compare|alignai/findings/[^/]+/mediate|briefdna/query|simulations|doneproof/verify|assistant|execution-plan/generate)$"
)


def _origin_is_allowed(origin_value: str) -> bool:
    cfg = get_settings()
    clean = (origin_value or "").strip().rstrip("/")
    if not clean:
        return False
    if clean in cfg.cors_origin_list:
        return True
    dev_rx = cfg.dev_cors_origin_regex
    if dev_rx and re.match(dev_rx, clean):
        return True
    return False


@app.middleware("http")
async def security_controls_middleware(request: Request, call_next):
    cfg = get_settings()
    path = request.url.path
    method = request.method.upper()

    # 1. Control #3 — CSRF Origin enforcement for cookie-authenticated state-changing requests
    #    (Bearer-header requests and non-cookie endpoints like /login, /register, guest /analyse
    #     are naturally CSRF-safe; cookie-authenticated mutations MUST come from an allowlisted Origin/Referer!)
    _csrf_exempt_paths = {
        "/api/auth/login",
        "/api/auth/register",
        "/api/analyse",
        "/api/analyse/clarify",
        "/api/analyse/extract-source",
        "/api/demo/judge-workspace",
    }
    _is_invite_token_post = bool(re.match(r"^/api/invitations/[^/]+/(?:request-otp|accept)$", path))
    if method in {"POST", "PUT", "PATCH", "DELETE"} and path not in _csrf_exempt_paths and not _is_invite_token_post:
        has_bearer = (request.headers.get("authorization") or "").lower().startswith("bearer ")
        has_session_cookie = bool(request.cookies.get("briefready_session"))
        if has_session_cookie and not has_bearer:
            req_origin = (request.headers.get("origin") or "").strip()
            if not req_origin and request.headers.get("referer"):
                p_ref = urlparse(request.headers["referer"])
                if p_ref.scheme and p_ref.netloc:
                    req_origin = f"{p_ref.scheme}://{p_ref.netloc}"
            if not _origin_is_allowed(req_origin):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF protection blocked cookie-authenticated request from an untrusted or missing Origin."},
                )

    # 2. Control #7 & #31 — Dual IP + User rate limiting on expensive AI / Multimodal / Verification endpoints
    if method == "POST" and _EXPENSIVE_AI_PATH_RE.match(path):
        client_ip = get_client_ip(request)
        ai_limit = max(5, int(cfg.ai_rate_limit_per_minute or 30))
        try:
            rate_limiter.check(f"ai_ip:{client_ip}", limit=ai_limit, window_seconds=60)
            auth_h = request.headers.get("authorization") or ""
            raw_tok = auth_h[7:].strip() if auth_h.lower().startswith("bearer ") else request.cookies.get("briefready_session")
            if raw_tok:
                payload = _decode_jwt_with_rotation(raw_tok)
                if payload and payload.get("sub"):
                    rate_limiter.check(f"ai_user:{payload['sub']}", limit=ai_limit, window_seconds=60)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 429:
                return JSONResponse(status_code=429, content={"detail": getattr(exc, "detail", "AI rate limit exceeded.")})

    response = await call_next(request)

    # 3. Defensive HTTP Security Headers
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if cfg.app_env.lower() == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Vary"] = "Authorization, Cookie"
    return response

app.include_router(auth_router.router)
app.include_router(demo_router.router)
app.include_router(analyse_router.router)
app.include_router(projects_router.router)
app.include_router(invitations_router.router)
app.include_router(briefs_router.router)
app.include_router(execution_router.router)
app.include_router(alignai_router.router)
app.include_router(briefdna_router.router)
app.include_router(simulator_router.router)
app.include_router(doneproof_router.router)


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
        "v7_modules": {
            "briefdna": {"enabled": True, "graph_rag": True, "cross_document_conflicts": True},
            "scope_simulator": {"enabled": True, "deterministic_cpm": True, "decimal_cost_math": True},
            "doneproof": {
                "enabled": True,
                "browser_verifier": browser_verifier_status(),
            },
        },
        "adaption_ai": adaption_client.status(),
    }


@app.get("/api/adaption/status", tags=["System"])
def adaption_status():
    return adaption_client.status()
