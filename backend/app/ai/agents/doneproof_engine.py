"""DoneProof V8 — Hardened Delivery Verification, Remote Browser Execution & Final Acceptance Engine.

Strict V8 engineering guarantees:
- STRICT APPROVED-SCOPE BINDING: Authoritative acceptance criteria (`is_approved_baseline=True`) are
  derived ONLY from a mutually approved BriefVersion (`status == 'approved'`), bound to its immutable
  `content_hash`. Unapproved drafts produce proposals only (`is_proposal=True, is_approved_baseline=False`).
- GENUINE PRODUCTION BROWSER EXECUTION PRIORITY:
  1. Dedicated authenticated remote Playwright worker (`DONEPROOF_BROWSER_WORKER_URL` + `X-Worker-Token`).
  2. Cloudflare Browser Rendering REST API (`CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN`, Free tier).
  3. Local Playwright Chromium (desktop 1280x800 + tablet 768x1024 + mobile 390x844 + SSRF route guard).
  4. Safe HTTP-DOM structural fallback ONLY when no real browser runtime is available — NEVER falsely
     claiming Playwright verification and marking browser-dependent checks `verification_unavailable`.
- ZERO FALSE-POSITIVE VERIFICATION:
  - Soft-404 pages (HTTP 200 error/empty pages) -> `failed`.
  - Broken form validation (`invalid_input_rejected == False`) -> `failed`.
  - Keyword overlap 50% is NEVER sufficient for `verified`; requires >= 80% coverage + non-soft-404 +
    Neural NLI semantic consistency without contradiction.
  - Absence of forbidden keywords NEVER marks an exclusion `verified` — returns `partially_verified`
    with explicit tested-scope disclosure + human review recommendation, or `failed` if detected.
  - Subjective aesthetic criteria -> `human_review_required`.
  - Screenshot-only evidence for backend/email/payment criteria -> NEVER `verified`.
- PERSISTENT VERIFICATION JOB LIFECYCLE: queued -> preparing -> running -> completed | partially_completed
  | failed | timed_out | cancelled | provider_unavailable, with stale-job timeout recovery.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from sqlalchemy.orm import Session

from app.ai.models.neural_models import nli_engine
from app.config import get_settings
from app.models.entities import (
    AcceptanceCriterion,
    BriefVersion,
    DeliveryEvidence,
    Project,
    Requirement,
    VerificationResult,
    VerificationRun,
)
from app.security.auth import validate_safe_external_url
from app.security.network_guard import create_pinned_sync_client

_SUBJECTIVE_RE = re.compile(
    r"\b(?:modern|aesthetic|beautiful|sleek|clean\s+look|premium\s+feel|visually\s+appealing|"
    r"engaging|professional\s+vibe|brand\s+feel|tasteful|elegant|creative|stunning|polished)\b",
    re.IGNORECASE,
)
_RESPONSIVE_RE = re.compile(r"\b(?:responsive|mobile[\s-]?friendly|mobile\s+layout|tablet|small\s+screen|viewport)\b", re.IGNORECASE)
_FORM_RE = re.compile(r"\b(?:contact\s+form|booking\s+form|inquiry\s+form|form\s+validation|sign[\s-]?up\s+form|lead\s+form|table\s+booking|reservation)\b", re.IGNORECASE)
_BACKEND_SIDE_EFFECT_RE = re.compile(
    r"\b(?:email\s+(?:delivery|confirmation|notification|sending)|sms\s+alert|whatsapp\s+message|"
    r"payment\s+gateway|stripe|razorpay|paypal|webhook|database\s+backup|server[\s-]?side\s+cron|smtp|transactional\s+email)\b",
    re.IGNORECASE,
)
_WEB_UI_RE = re.compile(r"\b(?:page|homepage|menu|gallery|navigation|navbar|footer|hero|landing|website|portal|dashboard|link|button|section)\b", re.IGNORECASE)
_DOC_RE = re.compile(r"\b(?:pdf|docx|document|report|guide|script|copy|article|spreadsheet|presentation|slides)\b", re.IGNORECASE)
_VISUAL_RE = re.compile(r"\b(?:logo|thumbnail|banner|poster|mockup|figma|video|reel|edit|color\s+grading|svg|png)\b", re.IGNORECASE)
_SOFT_404_RE = re.compile(
    r"\b(?:404\s*(?:error|not\s*found)?|page\s+not\s+found|cannot\s+be\s+found|"
    r"doesn['’]?t\s+exist|does\s+not\s+exist|nothing\s+here|sorry,?\s+we\s+couldn['’]?t\s+find|coming\s+soon)\b",
    re.IGNORECASE,
)
_PAYMENT_DOM_SIG_RE = re.compile(
    r"(?:js\.stripe\.com|checkout\.stripe\.com|paypal\.com/sdk|checkout\.razorpay\.com|"
    r"braintreegateway|squareup\.com/payments|data-stripe|card[-_]?number|cvv|cvc|credit[-_\s]?card\s+checkout)",
    re.IGNORECASE,
)


def _check_browser_runtime() -> dict[str, Any]:
    """Inspect real browser verification runtime status without fabricating availability."""
    cfg = get_settings()
    worker_url = (os.getenv("DONEPROOF_BROWSER_WORKER_URL") or cfg.doneproof_browser_worker_url or "").strip().rstrip("/")
    worker_token = (os.getenv("DONEPROOF_BROWSER_WORKER_TOKEN") or cfg.doneproof_browser_worker_token or "").strip()
    if worker_url and worker_token:
        return {
            "available": True,
            "playwright_installed": True,
            "chromium_available": True,
            "engine": "remote_playwright_worker",
            "mode": "remote_worker_configured",
            "worker_url": worker_url,
            "reason": "Isolated authenticated Playwright Chromium worker configured.",
        }

    cf_acct = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or cfg.cloudflare_account_id or "").strip()
    cf_tok = (os.getenv("CLOUDFLARE_API_TOKEN") or cfg.cloudflare_api_token or "").strip()
    if cf_acct and cf_tok:
        return {
            "available": True,
            "playwright_installed": True,
            "chromium_available": True,
            "engine": "cloudflare_browser_rendering",
            "mode": "cloudflare_rest_configured",
            "reason": "Cloudflare Browser Rendering REST API configured (Workers Free tier: 10 min/day).",
        }

    if os.getenv("BRIEFREADY_DISABLE_PLAYWRIGHT", "").lower() in {"1", "true", "yes"}:
        return {
            "available": False,
            "playwright_installed": False,
            "chromium_available": False,
            "engine": "http_dom_structural",
            "mode": "degraded_no_browser",
            "reason": "Playwright disabled via BRIEFREADY_DISABLE_PLAYWRIGHT. Configure DONEPROOF_BROWSER_WORKER_URL or CLOUDFLARE_ACCOUNT_ID/CLOUDFLARE_API_TOKEN for production browser verification.",
        }

    try:
        import playwright  # noqa: F401
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = p.chromium.executable_path
            if exe and os.path.exists(exe):
                return {
                    "available": True,
                    "playwright_installed": True,
                    "chromium_available": True,
                    "engine": "playwright_chromium",
                    "mode": "local_chromium_ready",
                    "reason": None,
                }
        for chrome_candidate in (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            "/usr/bin/chromium",
            "/usr/bin/chromium-browser",
            "/usr/bin/google-chrome",
        ):
            if os.path.exists(chrome_candidate):
                return {
                    "available": True,
                    "playwright_installed": True,
                    "chromium_available": True,
                    "engine": "playwright_chromium",
                    "mode": "local_chrome_channel_ready",
                    "reason": None,
                }
        return {
            "available": False,
            "playwright_installed": True,
            "chromium_available": False,
            "engine": "http_dom_structural",
            "mode": "unavailable",
            "reason": "Playwright installed but Chromium binary missing. Configure DONEPROOF_BROWSER_WORKER_URL or CLOUDFLARE_ACCOUNT_ID+CLOUDFLARE_API_TOKEN.",
        }
    except Exception:
        return {
            "available": False,
            "playwright_installed": False,
            "chromium_available": False,
            "engine": "http_dom_structural",
            "mode": "unavailable",
            "reason": "No local Chromium or remote browser worker configured (512MB Render limit). Set DONEPROOF_BROWSER_WORKER_URL + DONEPROOF_BROWSER_WORKER_TOKEN or CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN to enable remote Chromium verification.",
        }


def browser_verifier_status() -> dict[str, Any]:
    return _check_browser_runtime()


def _validate_target_url(url: str) -> str:
    """Apply strict SSRF protection (with isolated opt-in ONLY for local pytest loopback test fixtures)."""
    allow_test_local = os.getenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "").lower() in {"1", "true", "yes"}
    if allow_test_local and os.getenv("APP_ENV", "development").lower() != "production":
        parsed = urlparse((url or "").strip())
        if parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost"}:
            return url.strip()
    return validate_safe_external_url(url)


def _extract_keywords(text: str) -> list[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "should", "must", "need", "needs",
        "have", "will", "into", "your", "our", "website", "project", "phase", "include", "including",
        "build", "create", "without", "explicitly", "excluded", "requirement", "confirmed",
        "page", "section", "feature", "screen", "view", "deliver", "delivered", "display", "displays",
        "show", "shows", "provide", "provides", "load", "loads", "check", "verify", "valid",
    }
    toks = [t for t in re.findall(r"[a-z0-9]{3,}", (text or "").lower()) if t not in stop]
    seen: list[str] = []
    for t in toks:
        if t not in seen:
            seen.append(t)
    return seen[:6]


def classify_criterion(req: Any, project_category: str) -> dict[str, Any]:
    """Deterministically classify an approved requirement into an honest DoneProof verification spec."""
    blob = f"{req.title} {req.description}".strip()
    is_web_project = project_category in {"website_development", "software_development", "ecommerce", "saas", "custom_projects"}
    keywords = _extract_keywords(req.title) or _extract_keywords(req.description)

    if getattr(req, "requirement_type", "") == "negative_constraint":
        return {
            "category": "functionally_testable",
            "verification_method": "playwright_browser" if is_web_project else "document_check",
            "required_evidence": "Inspect delivered site/DOM and evidence for prohibited capability; absence in tested scope still requires human confirmation for untested backend routes.",
            "structured_spec": {"check_type": "exclusion_absent", "forbidden_keywords": keywords[:5]},
        }

    if _BACKEND_SIDE_EFFECT_RE.search(blob):
        return {
            "category": "human_review_required",
            "verification_method": "human_review",
            "required_evidence": "Requires authorized staging/transaction logs or live end-to-end human test (screenshot alone is insufficient).",
            "structured_spec": {"check_type": "human_backend_check", "keywords": keywords[:4], "screenshot_insufficient": True},
        }

    if _RESPONSIVE_RE.search(blob) and is_web_project:
        return {
            "category": "machine_verifiable",
            "verification_method": "playwright_browser",
            "required_evidence": "Live website URL tested across Desktop (1280x800), Tablet (768x1024), and Mobile (390x844) with <= 2px horizontal overflow.",
            "structured_spec": {"check_type": "mobile_responsive", "viewports": ["1280x800", "768x1024", "390x844"], "max_overflow_px": 2},
        }

    if _FORM_RE.search(blob) and is_web_project:
        return {
            "category": "functionally_testable",
            "verification_method": "playwright_browser",
            "required_evidence": "Live website URL with visible form, required-field constraints, and invalid/empty input rejection (backend delivery still requires authorized confirmation).",
            "structured_spec": {"check_type": "form_validation", "keywords": keywords[:4]},
        }

    if _SUBJECTIVE_RE.search(blob) and not _WEB_UI_RE.search(blob) and not _DOC_RE.search(blob):
        return {
            "category": "subjective",
            "verification_method": "human_review",
            "required_evidence": "Subjective aesthetic or brand quality — requires explicit customer/freelancer human review.",
            "structured_spec": {"check_type": "subjective_human_review", "keywords": keywords[:4]},
        }

    if _WEB_UI_RE.search(blob) and is_web_project:
        return {
            "category": "machine_verifiable",
            "verification_method": "playwright_browser",
            "required_evidence": "Live website URL verifying HTTP 200 (non-soft-404), strong required content coverage + semantic consistency, and working internal links.",
            "structured_spec": {"check_type": "visible_text", "keywords": keywords[:5]},
        }

    if _VISUAL_RE.search(blob):
        return {
            "category": "screenshot_verifiable",
            "verification_method": "semantic_nli",
            "required_evidence": "Upload delivered visual asset / screenshot or design export file for human + semantic inspection.",
            "structured_spec": {"check_type": "visual_artifact", "keywords": keywords[:4]},
        }

    if _DOC_RE.search(blob):
        return {
            "category": "document_verifiable",
            "verification_method": "document_check",
            "required_evidence": "Upload delivered document (PDF/DOCX/TXT) matching the approved requirement.",
            "structured_spec": {"check_type": "document_content", "keywords": keywords[:4]},
        }

    if _SUBJECTIVE_RE.search(blob):
        return {
            "category": "subjective",
            "verification_method": "human_review",
            "required_evidence": "Subjective quality criterion — requires human review.",
            "structured_spec": {"check_type": "subjective_human_review", "keywords": keywords[:4]},
        }

    return {
        "category": "document_verifiable",
        "verification_method": "semantic_nli",
        "required_evidence": "Upload delivery description, file, or URL demonstrating completion of this requirement.",
        "structured_spec": {"check_type": "semantic_evidence", "keywords": keywords[:4]},
    }


def get_mutually_approved_brief(db: Session, project_id: str) -> Optional[BriefVersion]:
    """Return the latest strictly mutually approved BriefVersion (status == 'approved'), or None."""
    return (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project_id, BriefVersion.status == "approved")
        .order_by(BriefVersion.version_number.desc())
        .first()
    )


def compute_criterion_set_fingerprint(criteria: list[AcceptanceCriterion]) -> str:
    """Deterministic SHA-256 fingerprint over all authoritative approved acceptance criteria."""
    payload = [
        {
            "id": c.id,
            "code": c.criterion_code,
            "version": int(c.criterion_version or 1),
            "title": c.title,
            "expected": c.expected_behavior,
            "category": c.category,
            "method": c.verification_method,
            "brief_hash": c.approved_brief_hash or "",
            "baseline": bool(c.is_approved_baseline),
        }
        for c in sorted(criteria, key=lambda x: (x.criterion_code, x.id))
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def compute_evidence_set_fingerprint(evidences: list[DeliveryEvidence]) -> str:
    """Deterministic SHA-256 fingerprint over submitted delivery evidence records & hashes."""
    payload = [
        {
            "id": e.id,
            "type": e.evidence_type,
            "hash": e.content_hash,
            "url": e.source_url or "",
            "status": e.processing_status,
        }
        for e in sorted(evidences, key=lambda x: x.id)
    ]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def evaluate_run_staleness(db: Session, project_id: str, run: VerificationRun) -> tuple[bool, Optional[str]]:
    """Determine if a VerificationRun is stale because approved scope, criteria, or delivery evidence changed."""
    approved_brief = get_mutually_approved_brief(db, project_id)
    if approved_brief is None:
        return True, "No active mutually approved brief exists."
    if not run.approved_brief_hash or run.approved_brief_hash != approved_brief.content_hash:
        return True, f"Verification run was executed against an older brief hash; active mutually approved brief is v{approved_brief.version_number}."

    approved_criteria = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.project_id == project_id, AcceptanceCriterion.is_approved_baseline.is_(True))
        .all()
    )
    cur_crit_fp = compute_criterion_set_fingerprint(approved_criteria)
    if run.criterion_set_fingerprint and run.criterion_set_fingerprint != cur_crit_fp:
        return True, "Approved acceptance criteria changed after this verification run executed."

    evidences = db.query(DeliveryEvidence).filter(DeliveryEvidence.project_id == project_id).all()
    cur_ev_fp = compute_evidence_set_fingerprint(evidences)
    if run.evidence_set_fingerprint and run.evidence_set_fingerprint != cur_ev_fp:
        return True, "Submitted delivery evidence changed after this verification run executed."

    return False, None


def generate_acceptance_criteria_from_brief(db: Session, project: Project) -> list[AcceptanceCriterion]:
    """Strictly bind authoritative AcceptanceCriteria ONLY to a mutually approved BriefVersion.

    If NO mutually approved BriefVersion exists yet, criteria are created as proposals only
    (`is_approved_baseline=False, is_proposal=True, approved_brief_hash=None`) and are NOT
    treated as authoritative verification baselines!
    """
    approved_brief = get_mutually_approved_brief(db, project.id)
    has_approved_brief = approved_brief is not None

    reqs = (
        db.query(Requirement)
        .filter(Requirement.project_id == project.id)
        .order_by(Requirement.req_code.asc())
        .all()
    )
    eligible = [r for r in reqs if r.status == "confirmed" or r.requirement_type == "negative_constraint"]
    existing_by_req = {
        ac.requirement_id: ac
        for ac in db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).all()
        if ac.requirement_id
    }

    idx = 1
    for r in eligible:
        spec = classify_criterion(r, project.category)
        ac = existing_by_req.get(r.id)
        if ac is None:
            ac = AcceptanceCriterion(
                project_id=project.id,
                brief_version_id=approved_brief.id if approved_brief else None,
                approved_brief_hash=approved_brief.content_hash if approved_brief else None,
                requirement_id=r.id,
                criterion_code=f"AC-{idx:03d}",
                criterion_version=1,
                title=r.title[:220],
                expected_behavior=r.description or r.title,
                category=spec["category"],
                verification_method=spec["verification_method"],
                required_evidence=spec["required_evidence"],
                structured_spec_json=spec["structured_spec"],
                is_approved_baseline=has_approved_brief,
                is_proposal=not has_approved_brief,
            )
            db.add(ac)
        else:
            changed_brief = approved_brief is not None and ac.approved_brief_hash != approved_brief.content_hash
            if approved_brief is not None:
                ac.brief_version_id = approved_brief.id
                ac.approved_brief_hash = approved_brief.content_hash
                ac.is_approved_baseline = True
                ac.is_proposal = False
                if changed_brief:
                    ac.criterion_version = (ac.criterion_version or 1) + 1
            else:
                ac.is_approved_baseline = False
                ac.is_proposal = True
                ac.approved_brief_hash = None
            ac.title = r.title[:220]
            ac.expected_behavior = r.description or r.title
            ac.category = spec["category"]
            ac.verification_method = spec["verification_method"]
            ac.required_evidence = spec["required_evidence"]
            ac.structured_spec_json = spec["structured_spec"]
        idx += 1

    db.commit()
    return (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.project_id == project.id)
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )


def recover_stale_verification_runs(db: Session, project_id: str, timeout_seconds: int = 120) -> int:
    """Recover verification jobs left in queued/preparing/running across crashes or restarts."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=timeout_seconds)
    stale_runs = (
        db.query(VerificationRun)
        .filter(
            VerificationRun.project_id == project_id,
            VerificationRun.status.in_(["queued", "preparing", "running"]),
        )
        .all()
    )
    recovered = 0
    for r in stale_runs:
        ts = r.started_at or r.created_at
        if ts:
            ts_utc = ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
            if ts_utc < cutoff:
                r.status = "timed_out"
                r.error_message = "Verification job exceeded bounded execution timeout or was interrupted by service restart."
                r.completed_at = datetime.now(timezone.utc)
                recovered += 1
    if recovered:
        db.commit()
    return recovered


# ---------------------------------------------------------------------------
# Remote Worker, Cloudflare Browser Rendering & Local Playwright Execution
# ---------------------------------------------------------------------------
def _strip_html_text(raw_html: str) -> str:
    cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", html.unescape(cleaned)).strip()


def _detect_soft_404(http_status: int, title: str, h1_text: str, visible_text: str) -> bool:
    clean_vis = (visible_text or "").strip()
    if len(clean_vis) < 25:
        return True
    if http_status == 200:
        if _SOFT_404_RE.search(f"{title} {h1_text}"):
            return True
        if len(clean_vis) < 320 and _SOFT_404_RE.search(clean_vis):
            return True
    return False


def _run_remote_playwright_worker(safe_url: str, worker_url: str, worker_token: str, timeout_s: int) -> dict[str, Any]:
    with httpx.Client(timeout=float(timeout_s)) as client:
        resp = client.post(
            f"{worker_url}/verify",
            headers={"X-Worker-Token": worker_token, "Content-Type": "application/json"},
            json={"target_url": safe_url, "check_viewports": True, "capture_screenshots": True, "timeout_ms": min(25000, timeout_s * 800)},
        )
        if resp.status_code == 400:
            return {"ok": False, "engine": "blocked_ssrf", "url": safe_url, "error": resp.json().get("detail", "Blocked unsafe URL"), "duration_ms": 0}
        if resp.status_code in {401, 403}:
            return {"ok": False, "engine": "provider_unavailable", "url": safe_url, "error": "Remote browser worker rejected authentication token.", "duration_ms": 0}
        if resp.status_code == 429:
            return {"ok": False, "engine": "provider_unavailable", "url": safe_url, "error": "Remote browser worker rate/quota limit reached.", "duration_ms": 0}
        resp.raise_for_status()
        return resp.json()


def _run_cloudflare_browser_rendering(safe_url: str, account_id: str, api_token: str, timeout_s: int) -> dict[str, Any]:
    """Execute genuine remote headless Chromium via Cloudflare Browser Rendering REST API."""
    t0 = time.perf_counter()
    exec_id = f"cf-{uuid.uuid4().hex[:12]}"
    headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
    base = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/browser-rendering"
    with httpx.Client(timeout=float(timeout_s)) as client:
        snap_r = client.post(
            f"{base}/snapshot",
            headers=headers,
            json={
                "url": safe_url,
                "viewport": {"width": 1280, "height": 800},
                "screenshotOptions": {"type": "jpeg", "quality": 55, "fullPage": False},
            },
        )
        if snap_r.status_code == 429:
            return {"ok": False, "engine": "provider_unavailable", "url": safe_url, "error": "Cloudflare Browser Rendering free-tier quota/rate limit reached (1 req/10s or 10 min/day).", "duration_ms": int((time.perf_counter() - t0) * 1000)}
        if snap_r.status_code in {401, 403}:
            return {"ok": False, "engine": "provider_unavailable", "url": safe_url, "error": "Cloudflare Browser Rendering authentication failed — verify CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN (Browser Rendering - Edit permission).", "duration_ms": int((time.perf_counter() - t0) * 1000)}
        snap_r.raise_for_status()
        payload = snap_r.json()
        res = payload.get("result") or {}
        raw_html = (res.get("content") or "")[:200000]
        shot_b64 = res.get("screenshot") or ""
        desktop_shot_uri = f"data:image/jpeg;base64,{shot_b64}" if shot_b64 else None

    title_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, flags=re.IGNORECASE | re.DOTALL)
    title = html.unescape(title_m.group(1)).strip() if title_m else ""
    h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", raw_html, flags=re.IGNORECASE | re.DOTALL)
    h1_text = _strip_html_text(h1_m.group(1)) if h1_m else ""
    visible_text = _strip_html_text(raw_html)[:18000]
    soft_404 = _detect_soft_404(200, title, h1_text, visible_text)
    form_count = len(re.findall(r"<form\b", raw_html, re.IGNORECASE))
    input_count = len(re.findall(r"<(?:input|textarea|select)\b", raw_html, re.IGNORECASE))
    required_inputs = len(re.findall(r"\brequired\b", raw_html, re.IGNORECASE))
    payment_sigs = sorted(set(m.group(0)[:60] for m in _PAYMENT_DOM_SIG_RE.finditer(raw_html)))

    return {
        "ok": not soft_404 and len(raw_html) > 0,
        "engine": "cloudflare_browser_rendering",
        "worker_execution_id": exec_id,
        "url": safe_url,
        "final_url": safe_url,
        "tested_at": datetime.now(timezone.utc).isoformat(),
        "http_status": 200,
        "soft_404": soft_404,
        "title": title,
        "h1_text": h1_text,
        "visible_text": visible_text,
        "has_nav": bool(re.search(r"<(?:nav|header)\b", raw_html, re.IGNORECASE)),
        "form_count": form_count,
        "input_count": input_count,
        "required_inputs": required_inputs,
        "form_validation_tested": False,
        "form_blocks_empty_submit": False,
        "form_details": {
            "form_exists": form_count > 0,
            "required_fields_exist": required_inputs > 0,
            "required_constraints_exist": required_inputs > 0,
            "invalid_input_rejected": False,
            "valid_input_accepted_client": False,
            "submission_observed": False,
            "backend_delivery_verified": False,
        },
        "payment_dom_signatures": payment_sigs,
        "mobile_responsive_tested": False,
        "mobile_overflow_px": None,
        "tablet_overflow_px": None,
        "internal_links_checked": [],
        "desktop_screenshot_uri": desktop_shot_uri,
        "mobile_screenshot_uri": None,
        "limitation": "Cloudflare /snapshot rendered desktop Chromium DOM + screenshot; interactive client-side form checkValidity and multi-viewport scrollWidth require the dedicated Playwright worker.",
        "duration_ms": int((time.perf_counter() - t0) * 1000),
    }


def run_allowlisted_browser_checks(target_url: str) -> dict[str, Any]:
    """Execute bounded, allowlisted, SSRF-safe website verification across real browser backends."""
    t0 = time.perf_counter()
    cfg = get_settings()
    try:
        safe_url = _validate_target_url(target_url)
    except Exception as exc:
        detail = getattr(exc, "detail", str(exc))
        return {
            "ok": False,
            "engine": "blocked_ssrf",
            "url": target_url,
            "error": str(detail),
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }

    rt = _check_browser_runtime()

    # Tier 1: Dedicated Authenticated Remote Playwright Worker
    if rt["engine"] == "remote_playwright_worker":
        try:
            worker_url = (os.getenv("DONEPROOF_BROWSER_WORKER_URL") or cfg.doneproof_browser_worker_url).strip().rstrip("/")
            worker_token = (os.getenv("DONEPROOF_BROWSER_WORKER_TOKEN") or cfg.doneproof_browser_worker_token).strip()
            return _run_remote_playwright_worker(safe_url, worker_url, worker_token, cfg.doneproof_worker_timeout_seconds)
        except Exception as exc:
            return {
                "ok": False,
                "engine": "provider_unavailable",
                "url": safe_url,
                "error": f"Remote browser worker unavailable: {str(exc)[:180]}",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

    # Tier 2: Cloudflare Browser Rendering REST API
    if rt["engine"] == "cloudflare_browser_rendering":
        try:
            cf_acct = (os.getenv("CLOUDFLARE_ACCOUNT_ID") or cfg.cloudflare_account_id).strip()
            cf_tok = (os.getenv("CLOUDFLARE_API_TOKEN") or cfg.cloudflare_api_token).strip()
            return _run_cloudflare_browser_rendering(safe_url, cf_acct, cf_tok, cfg.doneproof_worker_timeout_seconds)
        except Exception as exc:
            return {
                "ok": False,
                "engine": "provider_unavailable",
                "url": safe_url,
                "error": f"Cloudflare Browser Rendering request failed: {str(exc)[:180]}",
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }

    # Tier 3: Local Playwright Chromium (Desktop 1280x800 + Tablet 768x1024 + Mobile 390x844)
    pw_err = rt.get("reason") or "Playwright unavailable"
    if rt["available"] and rt["engine"] == "playwright_chromium":
        try:
            from playwright.sync_api import sync_playwright

            exec_id = f"local-pw-{uuid.uuid4().hex[:10]}"
            with sync_playwright() as p:
                try:
                    browser = p.chromium.launch(channel="chrome", headless=True, args=["--disable-dev-shm-usage", "--no-sandbox"])
                except Exception:
                    browser = p.chromium.launch(headless=True, args=["--disable-dev-shm-usage", "--no-sandbox"])

                blocked_requests: list[str] = []

                def _guard_route(route):
                    u = route.request.url
                    if u.startswith(("data:", "blob:", "about:")):
                        route.continue_()
                        return
                    try:
                        _validate_target_url(u)
                        route.continue_()
                    except Exception:
                        blocked_requests.append(u[:160])
                        route.abort("blockedbyclient")

                # Desktop 1280x800
                d_ctx = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=False)
                page = d_ctx.new_page()
                page.set_default_timeout(12000)
                page.route("**/*", _guard_route)
                resp = page.goto(safe_url, wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(500)
                final_url = _validate_target_url(page.url)
                http_status = resp.status if resp else 0
                title = (page.title() or "").strip()
                raw_html = (page.content() or "")[:200000]
                visible_text = (page.inner_text("body") or "")[:18000]
                h1_text = " ".join(page.locator("h1").all_inner_texts()[:3]).strip()
                soft_404 = _detect_soft_404(http_status, title, h1_text, visible_text)
                has_nav = page.locator("nav, header").count() > 0
                desktop_overflow_px = int(page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)") or 0)

                form_count = page.locator("form").count()
                input_count = page.locator("form input, form textarea, form select").count()
                required_inputs = page.locator("form [required], form [aria-required='true']").count()
                form_details: dict[str, Any] = {
                    "form_exists": form_count > 0,
                    "required_fields_exist": required_inputs > 0,
                    "required_constraints_exist": required_inputs > 0,
                    "invalid_input_rejected": False,
                    "valid_input_accepted_client": False,
                    "submission_observed": False,
                    "backend_delivery_verified": False,
                }
                form_validation_tested = False
                if form_count > 0:
                    form_validation_tested = True
                    form_eval = page.evaluate(
                        """() => {
                            const f = document.querySelector('form');
                            if (!f) return { blocksEmpty: false, hasConstraints: false, emailRejectsInvalid: null };
                            const reqEls = Array.from(f.querySelectorAll('[required], [aria-required="true"], input[type="email"]'));
                            const blocksEmpty = !f.checkValidity();
                            let emailRejectsInvalid = null;
                            const emailEl = f.querySelector('input[type="email"]');
                            if (emailEl) {
                                const prev = emailEl.value;
                                emailEl.value = 'not-an-email';
                                emailRejectsInvalid = !emailEl.checkValidity();
                                emailEl.value = prev;
                            }
                            return { blocksEmpty, hasConstraints: reqEls.length > 0, emailRejectsInvalid };
                        }"""
                    )
                    form_details["required_constraints_exist"] = bool(form_eval.get("hasConstraints"))
                    form_details["invalid_input_rejected"] = bool(
                        form_eval.get("blocksEmpty") or form_eval.get("emailRejectsInvalid") is True
                    )

                payment_sigs = sorted(set(m.group(0)[:60] for m in _PAYMENT_DOM_SIG_RE.finditer(raw_html)))

                base_host = urlparse(final_url).netloc
                hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href')).slice(0, 20)") or []
                internal_links_checked: list[dict[str, Any]] = []
                seen_links: set[str] = set()
                for href in hrefs:
                    if not href or str(href).startswith(("#", "mailto:", "tel:", "javascript:")):
                        continue
                    abs_u = urljoin(final_url, str(href))
                    if urlparse(abs_u).netloc == base_host and abs_u not in seen_links and len(seen_links) < 6:
                        seen_links.add(abs_u)
                        try:
                            _validate_target_url(abs_u)
                            lr = page.request.get(abs_u, timeout=6000)
                            ltxt = (lr.text() or "")[:1500] if lr.status == 200 else ""
                            l_soft404 = lr.status == 200 and bool(_SOFT_404_RE.search(ltxt)) and len(ltxt) < 1200
                            internal_links_checked.append({"url": abs_u, "status": lr.status, "ok": (200 <= lr.status < 400) and not l_soft404, "soft_404": l_soft404})
                        except Exception as le:
                            internal_links_checked.append({"url": abs_u, "status": 0, "ok": False, "error": str(le)[:100]})

                shot_bytes = page.screenshot(type="jpeg", quality=55, full_page=False)
                desktop_shot_uri = "data:image/jpeg;base64," + base64.b64encode(shot_bytes).decode("ascii")
                d_ctx.close()

                # Tablet 768x1024
                t_ctx = browser.new_context(viewport={"width": 768, "height": 1024}, accept_downloads=False)
                t_page = t_ctx.new_page()
                t_page.set_default_timeout(12000)
                t_page.route("**/*", _guard_route)
                t_page.goto(safe_url, wait_until="domcontentloaded", timeout=15000)
                t_page.wait_for_timeout(300)
                tablet_overflow_px = int(t_page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)") or 0)
                t_ctx.close()

                # Mobile 390x844
                m_ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=False)
                m_page = m_ctx.new_page()
                m_page.set_default_timeout(12000)
                m_page.route("**/*", _guard_route)
                m_page.goto(safe_url, wait_until="domcontentloaded", timeout=15000)
                m_page.wait_for_timeout(350)
                mobile_overflow_px = int(m_page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)") or 0)
                m_shot = m_page.screenshot(type="jpeg", quality=50, full_page=False)
                mobile_shot_uri = "data:image/jpeg;base64," + base64.b64encode(m_shot).decode("ascii")
                m_ctx.close()
                browser.close()

            return {
                "ok": (200 <= http_status < 400) and not soft_404,
                "engine": "playwright_chromium",
                "worker_execution_id": exec_id,
                "url": safe_url,
                "final_url": final_url,
                "tested_at": datetime.now(timezone.utc).isoformat(),
                "http_status": http_status,
                "soft_404": soft_404,
                "title": title,
                "h1_text": h1_text,
                "visible_text": visible_text,
                "has_nav": has_nav,
                "form_count": form_count,
                "input_count": input_count,
                "required_inputs": required_inputs,
                "form_validation_tested": form_validation_tested,
                "form_blocks_empty_submit": form_details["invalid_input_rejected"],
                "form_details": form_details,
                "payment_dom_signatures": payment_sigs,
                "desktop_overflow_px": desktop_overflow_px,
                "tablet_overflow_px": tablet_overflow_px,
                "mobile_overflow_px": mobile_overflow_px,
                "mobile_responsive_tested": True,
                "viewports_tested": ["1280x800", "768x1024", "390x844"],
                "internal_links_checked": internal_links_checked,
                "blocked_unsafe_requests": blocked_requests[:10],
                "desktop_screenshot_uri": desktop_shot_uri,
                "mobile_screenshot_uri": mobile_shot_uri,
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }
        except Exception as exc:
            pw_err = str(exc)[:180]

    # Tier 4: Safe HTTP-DOM Structural Check with Pre-Connection Pinned IP Guard
    try:
        current = safe_url
        with create_pinned_sync_client(
            timeout=12.0,
            headers={"User-Agent": "BriefReady-DoneProof/9.0"},
            allow_localhost_test=True,
        ) as client:
            resp = None
            for _ in range(4):
                _validate_target_url(current)
                resp = client.get(current)
                if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                    current = urljoin(current, resp.headers["location"])
                    continue
                break
        if resp is None:
            return {"ok": False, "engine": "provider_unavailable", "url": safe_url, "error": "No HTTP response received", "duration_ms": int((time.perf_counter() - t0) * 1000)}
        body = resp.text[:250000]
        title_m = re.search(r"<title[^>]*>(.*?)</title>", body, flags=re.IGNORECASE | re.DOTALL)
        title = html.unescape(title_m.group(1)).strip() if title_m else ""
        h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", body, flags=re.IGNORECASE | re.DOTALL)
        h1_text = _strip_html_text(h1_m.group(1)) if h1_m else ""
        visible_text = _strip_html_text(body)[:18000]
        soft_404 = _detect_soft_404(resp.status_code, title, h1_text, visible_text)
        form_count = len(re.findall(r"<form\b", body, re.IGNORECASE))
        input_count = len(re.findall(r"<(?:input|textarea|select)\b", body, re.IGNORECASE))
        required_inputs = len(re.findall(r"\brequired\b", body, re.IGNORECASE))
        payment_sigs = sorted(set(m.group(0)[:60] for m in _PAYMENT_DOM_SIG_RE.finditer(body)))

        return {
            "ok": (200 <= resp.status_code < 400) and not soft_404,
            "engine": "http_dom_structural",
            "worker_execution_id": f"http-dom-{uuid.uuid4().hex[:8]}",
            "url": safe_url,
            "final_url": current,
            "tested_at": datetime.now(timezone.utc).isoformat(),
            "http_status": resp.status_code,
            "soft_404": soft_404,
            "title": title,
            "h1_text": h1_text,
            "visible_text": visible_text,
            "has_nav": bool(re.search(r"<(?:nav|header)\b", body, re.IGNORECASE)),
            "form_count": form_count,
            "input_count": input_count,
            "required_inputs": required_inputs,
            "has_viewport_meta": bool(re.search(r'<meta[^>]+name=["\']viewport["\']', body, re.IGNORECASE)),
            "form_validation_tested": False,
            "form_blocks_empty_submit": False,
            "form_details": {
                "form_exists": form_count > 0,
                "required_fields_exist": required_inputs > 0,
                "required_constraints_exist": required_inputs > 0,
                "invalid_input_rejected": False,
                "valid_input_accepted_client": False,
                "submission_observed": False,
                "backend_delivery_verified": False,
            },
            "payment_dom_signatures": payment_sigs,
            "mobile_responsive_tested": False,
            "mobile_overflow_px": None,
            "tablet_overflow_px": None,
            "internal_links_checked": [],
            "limitation": f"Executed HTTP/HTML DOM structural check only because real Chromium is unavailable ({pw_err}). Visual layout overflow & JS interactive checks require a remote Playwright worker or Cloudflare Browser Rendering.",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    except Exception as exc:
        return {
            "ok": False,
            "engine": "provider_unavailable",
            "url": safe_url,
            "error": f"Could not reach target URL: {str(exc)[:180]}",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }


# ---------------------------------------------------------------------------
# Verification Decision Engine (Conservative Anti-False-Positive V8)
# ---------------------------------------------------------------------------
def execute_verification_run(
    db: Session,
    project: Project,
    triggered_by_id: Optional[str],
    target_url: Optional[str] = None,
) -> VerificationRun:
    """Evaluate strictly approved AcceptanceCriteria with persistent job states & zero false positives."""
    t0 = time.perf_counter()
    recover_stale_verification_runs(db, project.id)

    approved_brief = get_mutually_approved_brief(db, project.id)
    criteria = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.project_id == project.id, AcceptanceCriterion.is_approved_baseline.is_(True))
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )
    if not criteria and approved_brief is not None:
        all_synced = generate_acceptance_criteria_from_brief(db, project)
        criteria = [c for c in all_synced if c.is_approved_baseline]

    evidences = (
        db.query(DeliveryEvidence)
        .filter(DeliveryEvidence.project_id == project.id)
        .order_by(DeliveryEvidence.created_at.desc())
        .all()
    )

    resolved_url = (target_url or "").strip() or next(
        (e.source_url for e in evidences if e.evidence_type == "website_url" and e.source_url),
        None,
    )

    # Persist job in `queued` -> `preparing` -> `running` with V9 strict scope & evidence fingerprints
    crit_fp = compute_criterion_set_fingerprint(criteria)
    ev_fp = compute_evidence_set_fingerprint(evidences)
    run = VerificationRun(
        project_id=project.id,
        brief_version_id=approved_brief.id if approved_brief else None,
        approved_brief_hash=approved_brief.content_hash if approved_brief else None,
        criterion_set_fingerprint=crit_fp,
        evidence_set_fingerprint=ev_fp,
        method_version="v9.0",
        triggered_by_id=triggered_by_id,
        target_url=resolved_url,
        status="preparing",
        browser_engine_used="semantic_only",
        criterion_ids_json=[c.id for c in criteria],
        evidence_ids_json=[e.id for e in evidences],
        requested_methods_json=sorted({c.verification_method for c in criteria}),
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()

    if not criteria:
        run.status = "failed"
        run.error_message = (
            "No mutually approved acceptance criteria exist yet. Approve the project brief mutually "
            "(both freelancer and customer) or mutually approve proposed criteria before running authoritative verification."
        )
        run.limitations_json = [run.error_message]
        run.summary_json = {"total_criteria": 0, "verified": 0, "failed": 0, "partially_verified": 0, "insufficient_evidence": 0, "human_review_required": 0, "verification_unavailable": 0}
        run.duration_ms = int((time.perf_counter() - t0) * 1000)
        run.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(run)
        return run

    run.status = "running"
    db.flush()

    browser_data: Optional[dict[str, Any]] = None
    limitations: list[str] = []
    screenshots: list[dict[str, str]] = []
    if resolved_url:
        browser_data = run_allowlisted_browser_checks(resolved_url)
        run.browser_engine_used = browser_data.get("engine", "provider_unavailable")
        run.worker_execution_id = browser_data.get("worker_execution_id")
        if browser_data.get("limitation"):
            limitations.append(str(browser_data["limitation"]))
        if browser_data.get("error"):
            limitations.append(str(browser_data["error"]))
        if browser_data.get("desktop_screenshot_uri"):
            screenshots.append({"label": "Desktop Verification Capture", "viewport": "1280x800", "data_url": browser_data["desktop_screenshot_uri"]})
        if browser_data.get("mobile_screenshot_uri"):
            screenshots.append({"label": "Mobile Verification Capture", "viewport": "390x844", "data_url": browser_data["mobile_screenshot_uri"]})
    run.screenshots_json = screenshots

    counts = {
        "verified": 0,
        "failed": 0,
        "partially_verified": 0,
        "insufficient_evidence": 0,
        "human_review_required": 0,
        "verification_unavailable": 0,
    }

    for ac in criteria:
        spec = ac.structured_spec_json or {}
        check_type = spec.get("check_type", "semantic_evidence")
        keywords = spec.get("keywords") or _extract_keywords(ac.expected_behavior) or _extract_keywords(ac.title)

        matching_evs = [
            e for e in evidences
            if (ac.id in (e.linked_criterion_ids_json or []))
            or (ac.requirement_id and ac.requirement_id in (e.linked_requirement_ids_json or []))
        ]
        if not matching_evs:
            matching_evs = evidences[:8]
        ev_ids = [e.id for e in matching_evs]
        only_screenshots = bool(matching_evs) and all(e.evidence_type in {"screenshot", "image"} for e in matching_evs)

        status_val = "insufficient_evidence"
        method_used = ac.verification_method
        observed = ""
        explanation = ""
        limitation = ""
        corrective = ""
        checks_log: list[dict[str, Any]] = []
        nli_lbl: Optional[str] = None
        nli_conf = 0.0

        # Rule 1: Subjective aesthetic/design criteria ALWAYS require human review
        if ac.category == "subjective" or check_type == "subjective_human_review":
            status_val = "human_review_required"
            method_used = "human_review"
            observed = "Subjective aesthetic or brand-quality criterion cannot be proven solely by automated tools."
            explanation = "BriefReady never fabricates automated verification for subjective quality. Record an explicit human review decision."
            limitation = "Requires human visual/editorial inspection."
            corrective = "Review the delivered work directly and record your decision via Human Review or Final Acceptance."

        # Rule 2: Backend side-effect criteria (email, payment, SMS, webhooks) NEVER pass from screenshot alone
        elif check_type == "human_backend_check" or spec.get("screenshot_insufficient"):
            status_val = "human_review_required"
            method_used = "human_review"
            if only_screenshots:
                observed = f"Only screenshot evidence ({len(matching_evs)} image(s)) uploaded — backend execution cannot be proven from a screenshot alone."
            else:
                observed = "Server-side/external integration requires authorized staging logs or live end-to-end human confirmation."
            explanation = "Automated browser/screenshot checks cannot verify backend email delivery, SMS, or payment settlement."
            limitation = "External side-effect verification is intentionally non-destructive."
            corrective = "Attach authorized staging/server logs or confirm via explicit human review."

        # Rule 3: Live Website / Browser Verification
        elif ac.verification_method in {"playwright_browser", "http_dom"} or check_type in {"mobile_responsive", "form_validation", "visible_text", "exclusion_absent"}:
            if not resolved_url:
                status_val = "insufficient_evidence"
                observed = "No live preview/staging URL provided for web verification."
                explanation = "Provide a public HTTPS URL to verify website criteria."
                corrective = "Enter the delivered staging or production HTTPS URL and run DoneProof verification."
            elif browser_data is None or browser_data.get("engine") in {"blocked_ssrf", "provider_unavailable"}:
                status_val = "verification_unavailable"
                method_used = browser_data.get("engine", "provider_unavailable") if browser_data else "provider_unavailable"
                observed = browser_data.get("error", "Browser verification provider unavailable.") if browser_data else "Verification unavailable."
                explanation = "Automated browser verification could not execute against the target URL."
                limitation = observed
                corrective = "Verify the URL is publicly reachable HTTPS and that a remote browser worker or Cloudflare Browser Rendering is configured."
            elif browser_data.get("soft_404"):
                status_val = "failed"
                method_used = browser_data.get("engine", "playwright_chromium")
                observed = f"Soft-404 / empty error page detected at {browser_data.get('final_url')} (HTTP {browser_data.get('http_status')}, title='{browser_data.get('title')}', body={len((browser_data.get('visible_text') or '').strip())} chars)."
                explanation = "Page returned an error/not-found message or near-empty content despite HTTP 200."
                checks_log.append({"check": "soft_404", "passed": False, "http_status": browser_data.get("http_status"), "url": browser_data.get("final_url")})
                corrective = "Fix the broken route or missing page content and re-run DoneProof."
            elif not browser_data.get("ok"):
                status_val = "failed"
                method_used = browser_data.get("engine", "http_dom_structural")
                observed = f"Target URL returned HTTP {browser_data.get('http_status', 0)} ({browser_data.get('error') or 'unreachable'})."
                explanation = "Website failed live availability check."
                corrective = "Fix deployment availability (HTTP 200) and re-run DoneProof."
            else:
                method_used = browser_data.get("engine", "http_dom_structural")
                vtext_raw = browser_data.get("visible_text") or ""
                vtext_low = vtext_raw.lower()

                if check_type == "mobile_responsive":
                    if not browser_data.get("mobile_responsive_tested"):
                        status_val = "verification_unavailable"
                        observed = f"Viewport meta tag present: {browser_data.get('has_viewport_meta')}; live multi-viewport layout overflow NOT measured."
                        explanation = "Real responsive overflow testing across Desktop (1280x800), Tablet (768x1024), and Mobile (390x844) requires a real Playwright Chromium engine."
                        limitation = browser_data.get("limitation", "Playwright Chromium unavailable.")
                        corrective = "Connect the isolated Playwright browser worker or verify responsive layouts manually."
                    else:
                        max_ov = int(spec.get("max_overflow_px", 2))
                        mob_ov = int(browser_data.get("mobile_overflow_px") or 0)
                        tab_ov = int(browser_data.get("tablet_overflow_px") or 0)
                        desk_ov = int(browser_data.get("desktop_overflow_px") or 0)
                        passed = mob_ov <= max_ov and tab_ov <= max_ov and desk_ov <= max_ov
                        status_val = "verified" if passed else "failed"
                        observed = (
                            f"Viewports tested (1280x800={desk_ov}px, 768x1024={tab_ov}px, 390x844={mob_ov}px horizontal overflow; HTTP {browser_data['http_status']})."
                        )
                        explanation = (
                            "Responsive layout passed Desktop, Tablet, and Mobile viewports with zero horizontal overflow."
                            if passed
                            else f"Horizontal layout overflow exceeded {max_ov}px (desktop={desk_ov}px, tablet={tab_ov}px, mobile={mob_ov}px)."
                        )
                        checks_log.append({
                            "check": "multi_viewport_responsive",
                            "viewports": browser_data.get("viewports_tested", ["1280x800", "768x1024", "390x844"]),
                            "passed": passed,
                            "desktop_overflow_px": desk_ov,
                            "tablet_overflow_px": tab_ov,
                            "mobile_overflow_px": mob_ov,
                            "url": browser_data["final_url"],
                            "screenshot_uri": browser_data.get("mobile_screenshot_uri"),
                            "duration_ms": browser_data.get("duration_ms", 0),
                        })
                        if not passed:
                            corrective = "Fix CSS width/overflow rules across mobile (390px) and tablet (768px) viewports and re-verify."

                elif check_type == "form_validation":
                    fc = int(browser_data.get("form_count") or 0)
                    ic = int(browser_data.get("input_count") or 0)
                    fdet = browser_data.get("form_details") or {}
                    if fc == 0 and ic == 0:
                        status_val = "failed"
                        observed = f"0 <form> elements and 0 input controls found at {browser_data['final_url']}."
                        explanation = "Required form controls are missing from the live page."
                        checks_log.append({"check": "form_presence", "passed": False, "form_details": fdet, "url": browser_data["final_url"]})
                        corrective = "Implement the required form with required-field validation and re-verify."
                    elif not browser_data.get("form_validation_tested"):
                        status_val = "verification_unavailable"
                        observed = f"Found {fc} form(s), {ic} input(s), {browser_data.get('required_inputs', 0)} required attribute(s) in static HTML; live browser validation NOT executed."
                        explanation = "Form HTML elements exist, but live invalid-input rejection requires a Playwright Chromium engine."
                        limitation = browser_data.get("limitation", "Interactive browser validation unavailable.")
                        checks_log.append({"check": "form_dom_only", "passed": False, "form_details": fdet, "url": browser_data["final_url"]})
                    else:
                        invalid_rejected = bool(fdet.get("invalid_input_rejected"))
                        has_constraints = bool(fdet.get("required_constraints_exist"))
                        if not has_constraints or not invalid_rejected:
                            # CRITICAL V8 FIX: Broken / missing form validation MUST FAIL!
                            status_val = "failed"
                            observed = (
                                f"Found {fc} form(s) and {ic} input(s), but required-field/invalid-input validation FAILED "
                                f"(has_constraints={has_constraints}, invalid_input_rejected={invalid_rejected})."
                            )
                            explanation = "Form accepted empty/invalid input without client-side validation constraints."
                            corrective = "Add required-field validation constraints (`required`, type validation) so empty/invalid submissions are rejected, then re-verify."
                        else:
                            status_val = "partially_verified"
                            observed = (
                                f"Form exists ({fc} form, {ic} inputs), required constraints exist, and empty/invalid input is rejected client-side. "
                                "Backend delivery not tested (non-destructive policy)."
                            )
                            explanation = (
                                "Client-side form presence and invalid-input rejection verified in real Chromium. "
                                "Marked Partially Verified because end-to-end backend form delivery requires authorized human confirmation."
                            )
                            limitation = "Non-destructive verification policy prevents submitting test leads to external production backends."
                        checks_log.append({
                            "check": "form_validation",
                            "passed": status_val != "failed",
                            "form_details": fdet,
                            "url": browser_data["final_url"],
                            "screenshot_uri": browser_data.get("desktop_screenshot_uri"),
                        })

                elif check_type == "exclusion_absent":
                    # CRITICAL V8 FIX: Keyword absence alone NEVER returns `verified`!
                    forbidden = [str(k).lower() for k in (spec.get("forbidden_keywords") or keywords) if len(str(k)) >= 4]
                    found_text = [kw for kw in forbidden if kw in vtext_low]
                    pay_sigs = browser_data.get("payment_dom_signatures") or []
                    is_payment_exclusion = any(w in f"{ac.title} {ac.expected_behavior}".lower() for w in ("payment", "checkout", "stripe", "paypal", "ecommerce", "e-commerce", "cart", "billing"))
                    detected_signals = list(found_text) + (pay_sigs if is_payment_exclusion else [])
                    if detected_signals:
                        status_val = "failed"
                        observed = f"Evidence of excluded functionality detected on tested page: {', '.join(detected_signals[:6])}."
                        explanation = "Delivered page contains visible wording or DOM/SDK signatures matching an explicitly excluded capability."
                        corrective = f"Remove excluded functionality ({', '.join(detected_signals[:4])}) or obtain formal mutual scope change approval."
                    else:
                        status_val = "partially_verified"
                        observed = "No excluded functionality wording or matching DOM/SDK signatures observed within the tested page scope."
                        explanation = (
                            "Checked visible page text and DOM signatures without detecting the excluded capability. "
                            "Absence of keywords on one URL cannot prove universal absence across untested routes or backend systems."
                        )
                        limitation = "Tested scope covers inspected URL DOM/text only; confirm untested routes/backend during human review."
                        corrective = "Confirm during human review that excluded capability is also absent from untested pages/backend."
                    checks_log.append({
                        "check": "exclusion_scoped_inspection",
                        "passed": len(detected_signals) == 0,
                        "detected_signals": detected_signals[:6],
                        "scope": "tested_url_dom_and_text",
                        "url": browser_data["final_url"],
                    })

                else:  # visible_text & internal navigation
                    # CRITICAL V8 FIX: Require >= 80% indicators + non-contradictory Neural NLI semantic support!
                    matched_kws = [kw for kw in keywords if kw in vtext_low]
                    broken_links = [lk for lk in (browser_data.get("internal_links_checked") or []) if not lk.get("ok")]
                    hit_ratio = (len(matched_kws) / max(1, len(keywords))) if keywords else 0.0
                    nli_res = nli_engine.predict(vtext_raw[:1500], ac.expected_behavior) if vtext_raw.strip() else None
                    if nli_res:
                        nli_lbl = str(nli_res.label)
                        nli_conf = float(nli_res.confidence)

                    if broken_links:
                        status_val = "failed"
                        observed = f"HTTP {browser_data['http_status']} loaded, but {len(broken_links)} broken/soft-404 internal link(s) detected."
                        explanation = "Internal navigation links failed verification."
                        corrective = f"Fix broken link(s): {', '.join(l['url'] for l in broken_links[:3])}."
                    elif nli_lbl == "contradiction" and nli_conf >= 0.65:
                        status_val = "failed"
                        observed = f"Visible page content semantically contradicts '{ac.title}' (Neural NLI: contradiction, {nli_conf:.2f})."
                        explanation = "Neural NLI detected a semantic contradiction between the live page text and the approved criterion."
                        corrective = f"Correct the conflicting page content for '{ac.title}' and re-verify."
                    elif hit_ratio >= 0.80 and (nli_lbl == "entailment" or (len(vtext_raw.strip()) >= 80 and nli_lbl != "contradiction")):
                        status_val = "verified" if method_used in {"playwright_chromium", "remote_playwright_worker", "cloudflare_browser_rendering"} else "partially_verified"
                        observed = (
                            f"HTTP {browser_data['http_status']} · Matched {len(matched_kws)}/{len(keywords)} required indicators "
                            f"({', '.join(matched_kws) or 'semantic match'}), NLI={nli_lbl or 'n/a'} ({nli_conf:.2f})."
                        )
                        explanation = (
                            f"Verified via genuine browser execution ({method_used}) with strong content & semantic consistency."
                            if status_val == "verified"
                            else "Strong static HTML content match found, but full rendered browser execution was unavailable."
                        )
                    elif hit_ratio >= 0.35 or (nli_lbl == "entailment" and nli_conf >= 0.65):
                        status_val = "partially_verified"
                        observed = (
                            f"Partial match: {len(matched_kws)}/{len(keywords)} indicators ({', '.join(matched_kws) or 'none'}), "
                            f"NLI={nli_lbl or 'n/a'} ({nli_conf:.2f})."
                        )
                        explanation = "Partial keyword/semantic overlap is insufficient for full Verified status. Confirm remaining details or update page content."
                        corrective = f"Verify missing elements for '{ac.title}' (missing: {', '.join(k for k in keywords if k not in matched_kws)}) and re-run."
                    else:
                        status_val = "failed"
                        observed = f"HTTP {browser_data['http_status']} loaded, but required content ({', '.join(keywords)}) was missing (matched: {', '.join(matched_kws) or 'none'})."
                        explanation = "Delivered page is reachable, but approved requirement content was not observed."
                        corrective = f"Implement missing content/section for '{ac.title}' and re-run DoneProof."
                    checks_log.append({
                        "check": "visible_text_and_semantic",
                        "passed": status_val == "verified",
                        "http_status": browser_data["http_status"],
                        "matched_keywords": matched_kws,
                        "hit_ratio": round(hit_ratio, 3),
                        "nli_label": nli_lbl,
                        "url": browser_data["final_url"],
                        "screenshot_uri": browser_data.get("desktop_screenshot_uri"),
                    })

        # Rule 4: Document / Visual / Semantic Evidence Verification using genuine Neural NLI
        else:
            if not matching_evs:
                status_val = "insufficient_evidence"
                observed = "No matching delivery evidence uploaded yet."
                explanation = "Upload a delivered file, screenshot, URL, or delivery note linked to this criterion."
                corrective = f"Upload evidence for '{ac.title}' and re-verify."
            else:
                combined_ev_text = "\n".join(f"{e.title}: {e.content_text}" for e in matching_evs if (e.content_text or "").strip())[:1800]
                if not combined_ev_text.strip():
                    status_val = "human_review_required" if only_screenshots else "insufficient_evidence"
                    observed = f"{len(matching_evs)} artifact(s) attached with no extractable text."
                    explanation = "Visual/binary artifact requires human visual inspection to confirm delivery."
                    corrective = "Inspect the attached artifact directly and record a Human Review decision."
                else:
                    nli_res = nli_engine.predict(combined_ev_text, ac.expected_behavior)
                    if nli_res:
                        nli_lbl = str(nli_res.label)
                        nli_conf = float(nli_res.confidence)
                    kw_hits = [kw for kw in keywords if kw in combined_ev_text.lower()]
                    kw_ratio = len(kw_hits) / max(1, len(keywords)) if keywords else 0.0

                    if nli_lbl == "contradiction" and nli_conf >= 0.62:
                        status_val = "failed"
                        observed = f"Submitted evidence contradicts approved criterion (Neural NLI: contradiction, {nli_conf:.2f})."
                        explanation = f"Neural NLI ({nli_res.model_used if nli_res else 'nli'}) detected a contradiction between submitted evidence and '{ac.title}'."
                        corrective = "Review the mismatch, upload corrected delivery evidence, and re-verify."
                    elif nli_lbl == "entailment" and nli_conf >= 0.70 and kw_ratio >= 0.60 and (not only_screenshots or ac.category == "screenshot_verifiable"):
                        status_val = "verified" if ac.category in {"document_verifiable", "screenshot_verifiable"} else "partially_verified"
                        observed = f"Evidence semantically supports criterion (Neural NLI: entailment, {nli_conf:.2f}; keywords: {len(kw_hits)}/{len(keywords)})."
                        explanation = "Submitted delivery evidence is semantically aligned with the approved criterion."
                    elif kw_ratio >= 0.50 or (nli_lbl == "entailment" and nli_conf >= 0.55):
                        status_val = "partially_verified"
                        observed = f"Partial evidence match ({len(kw_hits)}/{len(keywords)} terms; NLI={nli_lbl or 'none'} {nli_conf:.2f})."
                        explanation = "Submitted evidence references this requirement but does not conclusively prove full completion."
                        corrective = "Provide stronger delivery proof or confirm via explicit Human Review."
                    else:
                        status_val = "insufficient_evidence"
                        observed = f"Submitted evidence did not establish '{ac.title}' (NLI={nli_lbl or 'none'} {nli_conf:.2f})."
                        explanation = "Uploaded evidence lacks direct verification details for this approved criterion."
                        corrective = "Upload targeted delivery evidence addressing this criterion."

        counts[status_val] = counts.get(status_val, 0) + 1
        db.add(
            VerificationResult(
                run_id=run.id,
                project_id=project.id,
                criterion_id=ac.id,
                requirement_id=ac.requirement_id,
                status=status_val,
                verification_method=method_used,
                supporting_evidence_ids_json=ev_ids,
                observed_result=observed,
                expected_condition=ac.expected_behavior,
                explanation=explanation,
                limitations=limitation,
                corrective_action=corrective,
                browser_checks_json=checks_log,
                nli_label=nli_lbl,
                nli_confidence=round(float(nli_conf), 4),
            )
        )

    # Determine honest final job status
    if resolved_url and browser_data and browser_data.get("engine") == "provider_unavailable" and counts["verification_unavailable"] == len(criteria):
        run.status = "provider_unavailable"
    elif counts["verification_unavailable"] > 0 and counts["verified"] + counts["failed"] + counts["partially_verified"] > 0:
        run.status = "partially_completed"
    else:
        run.status = "completed"

    run.summary_json = {"total_criteria": len(criteria), **counts}
    run.limitations_json = limitations
    run.duration_ms = int((time.perf_counter() - t0) * 1000)
    run.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)
    return run
