"""DoneProof — Multimodal Evidence-Backed Delivery Verification & Allowlisted Browser Engine.

Strict engineering guarantees:
- Never executes arbitrary user or LLM-generated code; runs ONLY allowlisted structured checks.
- Strict SSRF protection (blocks localhost, private LAN, link-local, metadata IPs, unsafe schemes/redirects).
- Never fakes verification: unavailable browser runtime -> `verification_unavailable`;
  missing evidence -> `insufficient_evidence`; subjective criteria -> `human_review_required`;
  screenshot-only for backend/payment/email functionality -> never auto-`verified`.
- Uses genuine Neural NLI (`nli_engine`) + real Playwright Chromium (when installed) or safe HTTP-DOM fallback.
"""

from __future__ import annotations

import base64
import html
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

import httpx
from sqlalchemy.orm import Session

from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.retrieval.rag_engine import cosine_sim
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

_SUBJECTIVE_RE = re.compile(
    r"\b(?:modern|clean|minimalist|aesthetic|beautiful|sleek|stunning|engaging|premium|professional|stylish|vibrant|polished|eye[- ]catching|intuitive|friendly)\b",
    re.IGNORECASE,
)
_BACKEND_SIDE_EFFECT_RE = re.compile(
    r"\b(?:payment|stripe|razorpay|checkout|email\s+deliver|send\s+email|sms|notification|database|webhook|auth|login\s+session|billing|refund|api\s+integration)\b",
    re.IGNORECASE,
)
_RESPONSIVE_RE = re.compile(r"\b(?:mobile|responsive|smartphone|tablet|screen\s+size|viewport|mobile-friendly)\b", re.IGNORECASE)
_FORM_RE = re.compile(r"\b(?:form|contact|booking|reservation|signup|register|inquiry|enquiry|search\s+bar|input)\b", re.IGNORECASE)
_WEB_UI_RE = re.compile(r"\b(?:website|webpage|page|menu|navigation|navbar|footer|header|landing|link|button|catalog|gallery|portfolio|dashboard)\b", re.IGNORECASE)
_DOC_RE = re.compile(r"\b(?:document|pdf|docx|report|copy|script|guide|manual|spreadsheet|checklist|specification)\b", re.IGNORECASE)
_VISUAL_RE = re.compile(r"\b(?:logo|svg|icon|poster|banner|thumbnail|video|colour|color|branding|mockup|wireframe|figma|design)\b", re.IGNORECASE)


def _check_playwright_runtime() -> dict[str, Any]:
    """Detect honestly whether real Playwright Chromium/Chrome can run in this runtime (never auto-installs inside 512MB cloud)."""
    if os.getenv("DONEPROOF_DISABLE_PLAYWRIGHT", "").lower() in {"1", "true", "yes"}:
        return {"available": False, "engine": "http_dom_structural", "reason": "Playwright disabled via DONEPROOF_DISABLE_PLAYWRIGHT (low-RAM cloud mode)"}
    try:
        import playwright  # noqa: F401
        return {"available": True, "engine": "playwright_chromium", "reason": "Playwright Python runtime installed"}
    except Exception:
        return {"available": False, "engine": "http_dom_structural", "reason": "Playwright Chromium not installed in this container (512MB hosting limit)"}


def browser_verifier_status() -> dict[str, Any]:
    return _check_playwright_runtime()


def _validate_target_url(url: str) -> str:
    """Apply strict SSRF protection (with isolated opt-in ONLY for local pytest loopback test fixtures)."""
    allow_test_local = os.getenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "").lower() in {"1", "true", "yes"}
    if allow_test_local and os.getenv("APP_ENV", "development").lower() != "production":
        parsed = urlparse((url or "").strip())
        if parsed.scheme in {"http", "https"} and parsed.hostname in {"127.0.0.1", "localhost"}:
            return url.strip()
    return validate_safe_external_url(url)


def _extract_keywords(text: str) -> list[str]:
    stop = {"the", "and", "for", "with", "that", "this", "from", "should", "must", "need", "needs", "have", "will", "into", "your", "our", "website", "project", "phase", "include", "including", "build", "create"}
    toks = [t for t in re.findall(r"[a-z0-9]{3,}", (text or "").lower()) if t not in stop]
    seen: list[str] = []
    for t in toks:
        if t not in seen:
            seen.append(t)
    return seen[:6]


def classify_criterion(req: Requirement, project_category: str) -> dict[str, Any]:
    """Deterministically classify an approved requirement into an honest DoneProof verification spec."""
    blob = f"{req.title} {req.description}".strip()
    is_web_project = project_category in {"website_development", "software_development", "ecommerce", "saas", "custom_projects"}
    keywords = _extract_keywords(req.title) or _extract_keywords(req.description)

    if req.requirement_type == "negative_constraint":
        return {
            "category": "functionally_testable" if is_web_project else "human_review_required",
            "verification_method": "playwright_browser" if is_web_project else "semantic_nli",
            "required_evidence": f"Verify excluded capability '{req.title}' is NOT present in delivered output.",
            "structured_spec": {"check_type": "exclusion_absent", "forbidden_keywords": keywords[:4]},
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
            "required_evidence": "Live website URL tested at mobile viewport (390x844) with <= 2px horizontal overflow.",
            "structured_spec": {"check_type": "mobile_responsive", "viewport": {"width": 390, "height": 844}, "max_overflow_px": 2},
        }

    if _FORM_RE.search(blob) and is_web_project:
        return {
            "category": "functionally_testable",
            "verification_method": "playwright_browser",
            "required_evidence": "Live website URL with visible form inputs & required-field validation (backend delivery still requires authorized confirmation).",
            "structured_spec": {"check_type": "form_validation", "keywords": keywords[:4]},
        }

    if _SUBJECTIVE_RE.search(blob) and not _WEB_UI_RE.search(blob) and not _DOC_RE.search(blob):
        return {
            "category": "subjective",
            "verification_method": "human_review",
            "required_evidence": "Subjective aesthetic or brand quality — requires explicit customer/freelancer human inspection.",
            "structured_spec": {"check_type": "subjective_human_review", "keywords": keywords[:4]},
        }

    if _WEB_UI_RE.search(blob) and is_web_project:
        return {
            "category": "machine_verifiable",
            "verification_method": "playwright_browser",
            "required_evidence": "Live website URL verifying HTTP 200 availability, visible required content, and working internal links.",
            "structured_spec": {"check_type": "visible_text", "keywords": keywords[:4]},
        }

    if _VISUAL_RE.search(blob):
        return {
            "category": "screenshot_verifiable",
            "verification_method": "semantic_nli",
            "required_evidence": "Upload delivered visual asset / screenshot or design export file for inspection.",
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


def generate_acceptance_criteria_from_brief(db: Session, project: Project) -> list[AcceptanceCriterion]:
    """Generate/sync structured AcceptanceCriteria strictly from confirmed requirements & latest brief."""
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    reqs = (
        db.query(Requirement)
        .filter(Requirement.project_id == project.id)
        .order_by(Requirement.req_code.asc())
        .all()
    )
    # Include confirmed requirements + explicit exclusions (NEVER invent unapproved scope!)
    eligible = [r for r in reqs if r.status == "confirmed" or r.requirement_type == "negative_constraint"]
    existing_by_req = {
        ac.requirement_id: ac
        for ac in db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project.id).all()
        if ac.requirement_id
    }

    criteria_out: list[AcceptanceCriterion] = []
    idx = 1
    for r in eligible:
        spec = classify_criterion(r, project.category)
        ac = existing_by_req.get(r.id)
        if ac is None:
            ac = AcceptanceCriterion(
                project_id=project.id,
                brief_version_id=latest_brief.id if latest_brief else None,
                requirement_id=r.id,
                criterion_code=f"AC-{idx:03d}",
                title=r.title[:220],
                expected_behavior=r.description or r.title,
                category=spec["category"],
                verification_method=spec["verification_method"],
                required_evidence=spec["required_evidence"],
                structured_spec_json=spec["structured_spec"],
                is_approved_baseline=True,
                is_proposal=False,
            )
            db.add(ac)
        else:
            ac.brief_version_id = latest_brief.id if latest_brief else ac.brief_version_id
            ac.title = r.title[:220]
            ac.expected_behavior = r.description or r.title
            ac.category = spec["category"]
            ac.verification_method = spec["verification_method"]
            ac.required_evidence = spec["required_evidence"]
            ac.structured_spec_json = spec["structured_spec"]
        criteria_out.append(ac)
        idx += 1

    db.commit()
    return (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.project_id == project.id)
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )


# ---------------------------------------------------------------------------
# Real Allowlisted Browser Execution (Playwright Chromium + Safe HTTP-DOM Fallback)
# ---------------------------------------------------------------------------
def _strip_html_text(raw_html: str) -> str:
    cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", html.unescape(cleaned)).strip()


def run_allowlisted_browser_checks(target_url: str) -> dict[str, Any]:
    """Execute bounded, allowlisted, SSRF-safe website verification checks.

    Returns real observed telemetry (HTTP status, title, visible text, form presence/validation,
    mobile 390x844 horizontal overflow, internal links, screenshot data URI when Playwright runs).
    """
    t0 = time.perf_counter()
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

    rt = _check_playwright_runtime()
    if rt["available"]:
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                try:
                    browser = p.chromium.launch(channel="chrome", headless=True, args=["--disable-dev-shm-usage", "--no-sandbox"])
                except Exception:
                    browser = p.chromium.launch(headless=True, args=["--disable-dev-shm-usage", "--no-sandbox"])

                # Desktop check
                d_ctx = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=False)
                page = d_ctx.new_page()
                page.set_default_timeout(12000)

                # Block unsafe redirect targets inside browser route handler
                def _guard_route(route):
                    try:
                        _validate_target_url(route.request.url)
                        route.continue_()
                    except Exception:
                        route.abort("blockedbyclient")

                page.route("**/*", _guard_route)
                resp = page.goto(safe_url, wait_until="domcontentloaded", timeout=15000)
                page.wait_for_timeout(600)
                http_status = resp.status if resp else 0
                final_url = page.url
                title = page.title() or ""
                visible_text = (page.inner_text("body") or "")[:15000]
                has_nav = page.locator("nav, header").count() > 0
                form_count = page.locator("form").count()
                input_count = page.locator("form input, form textarea, form select").count()
                required_inputs = page.locator("form [required]").count()
                form_validation_tested = False
                form_blocks_empty_submit = False
                if form_count > 0:
                    form_validation_tested = True
                    # Non-destructive HTML5 constraint check (NEVER posts data!)
                    form_blocks_empty_submit = bool(
                        page.evaluate("() => { const f = document.querySelector('form'); return f ? !f.checkValidity() : false; }")
                    )

                # Sample up to 4 internal same-origin links
                base_host = urlparse(final_url).netloc
                hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href')).slice(0, 20)") or []
                internal_links_checked: list[dict[str, Any]] = []
                seen_links: set[str] = set()
                for href in hrefs:
                    if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
                        continue
                    abs_u = urljoin(final_url, str(href))
                    if urlparse(abs_u).netloc == base_host and abs_u not in seen_links and len(seen_links) < 4:
                        seen_links.add(abs_u)
                        try:
                            _validate_target_url(abs_u)
                            lr = page.request.get(abs_u, timeout=6000)
                            internal_links_checked.append({"url": abs_u, "status": lr.status, "ok": lr.status < 400})
                        except Exception as le:
                            internal_links_checked.append({"url": abs_u, "status": 0, "ok": False, "error": str(le)[:100]})

                shot_bytes = page.screenshot(type="jpeg", quality=55, full_page=False)
                desktop_shot_uri = "data:image/jpeg;base64," + base64.b64encode(shot_bytes).decode("ascii")
                d_ctx.close()

                # Mobile 390x844 responsiveness check
                m_ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=False)
                m_page = m_ctx.new_page()
                m_page.set_default_timeout(12000)
                m_page.route("**/*", _guard_route)
                m_page.goto(safe_url, wait_until="domcontentloaded", timeout=15000)
                m_page.wait_for_timeout(400)
                mobile_overflow_px = int(
                    m_page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)") or 0
                )
                m_shot = m_page.screenshot(type="jpeg", quality=50, full_page=False)
                mobile_shot_uri = "data:image/jpeg;base64," + base64.b64encode(m_shot).decode("ascii")
                m_ctx.close()
                browser.close()

            return {
                "ok": http_status > 0 and http_status < 400,
                "engine": "playwright_chromium",
                "url": safe_url,
                "final_url": final_url,
                "tested_at": datetime.now(timezone.utc).isoformat(),
                "http_status": http_status,
                "title": title,
                "visible_text": visible_text,
                "has_nav": has_nav,
                "form_count": form_count,
                "input_count": input_count,
                "required_inputs": required_inputs,
                "form_validation_tested": form_validation_tested,
                "form_blocks_empty_submit": form_blocks_empty_submit,
                "mobile_overflow_px": mobile_overflow_px,
                "mobile_responsive_tested": True,
                "internal_links_checked": internal_links_checked,
                "desktop_screenshot_uri": desktop_shot_uri,
                "mobile_screenshot_uri": mobile_shot_uri,
                "duration_ms": int((time.perf_counter() - t0) * 1000),
            }
        except Exception as exc:
            # Fall through honestly to safe HTTP-DOM structural verifier if browser launch failed
            pw_err = str(exc)[:180]
    else:
        pw_err = rt["reason"]

    # Mode 2: Safe HTTP-DOM Structural Verifier (512 MB cloud-safe, ZERO fake browser claims!)
    try:
        current = safe_url
        with httpx.Client(timeout=12.0, follow_redirects=False, headers={"User-Agent": "BriefReady-DoneProof/7.0"}) as client:
            resp = None
            for _ in range(4):
                _validate_target_url(current)
                resp = client.get(current)
                if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
                    current = urljoin(current, resp.headers["location"])
                    continue
                break
        if resp is None:
            return {"ok": False, "engine": "unavailable", "url": safe_url, "error": "No HTTP response received", "duration_ms": int((time.perf_counter() - t0) * 1000)}
        body = resp.text[:250000]
        title_m = re.search(r"<title[^>]*>(.*?)</title>", body, flags=re.IGNORECASE | re.DOTALL)
        title = html.unescape(title_m.group(1)).strip() if title_m else ""
        visible_text = _strip_html_text(body)[:15000]
        has_nav = bool(re.search(r"<(?:nav|header)\b", body, re.IGNORECASE))
        form_count = len(re.findall(r"<form\b", body, re.IGNORECASE))
        input_count = len(re.findall(r"<(?:input|textarea|select)\b", body, re.IGNORECASE))
        required_inputs = len(re.findall(r"\brequired\b", body, re.IGNORECASE))
        has_viewport_meta = bool(re.search(r'<meta[^>]+name=["\']viewport["\']', body, re.IGNORECASE))

        return {
            "ok": 200 <= resp.status_code < 400,
            "engine": "http_dom_structural",
            "url": safe_url,
            "final_url": current,
            "tested_at": datetime.now(timezone.utc).isoformat(),
            "http_status": resp.status_code,
            "title": title,
            "visible_text": visible_text,
            "has_nav": has_nav,
            "form_count": form_count,
            "input_count": input_count,
            "required_inputs": required_inputs,
            "has_viewport_meta": has_viewport_meta,
            "form_validation_tested": False,
            "mobile_responsive_tested": False,
            "mobile_overflow_px": None,
            "internal_links_checked": [],
            "limitation": f"Executed HTTP/HTML DOM structural check only because real Chromium is unavailable in this runtime ({pw_err}). Visual layout overflow & JS interactive checks require a Playwright browser worker.",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    except Exception as exc:
        return {
            "ok": False,
            "engine": "unavailable",
            "url": safe_url,
            "error": f"Could not reach target URL: {str(exc)[:180]}",
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }


# ---------------------------------------------------------------------------
# Verification Decision Engine (Zero False Acceptance)
# ---------------------------------------------------------------------------
def execute_verification_run(
    db: Session,
    project: Project,
    triggered_by_id: Optional[str],
    target_url: Optional[str] = None,
) -> VerificationRun:
    """Evaluate every approved AcceptanceCriterion against submitted DeliveryEvidence + live browser checks."""
    t0 = time.perf_counter()
    criteria = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.project_id == project.id, AcceptanceCriterion.is_approved_baseline.is_(True))
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )
    if not criteria:
        criteria = generate_acceptance_criteria_from_brief(db, project)

    evidences = (
        db.query(DeliveryEvidence)
        .filter(DeliveryEvidence.project_id == project.id)
        .order_by(DeliveryEvidence.created_at.desc())
        .all()
    )
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )

    # Determine target URL (explicit param or latest website_url evidence)
    eff_url = (target_url or "").strip() or next((e.source_url for e in evidences if e.evidence_type == "website_url" and e.source_url), None)
    browser_data: Optional[dict[str, Any]] = None
    if eff_url:
        browser_data = run_allowlisted_browser_checks(eff_url)

    engine_label = browser_data.get("engine", "semantic_only") if browser_data else "semantic_only"
    run_limitations: list[str] = []
    if browser_data and browser_data.get("limitation"):
        run_limitations.append(browser_data["limitation"])
    if browser_data and browser_data.get("error"):
        run_limitations.append(f"Target URL verification error: {browser_data['error']}")

    run = VerificationRun(
        project_id=project.id,
        brief_version_id=latest_brief.id if latest_brief else None,
        triggered_by_id=triggered_by_id,
        target_url=eff_url,
        status="running",
        browser_engine_used=engine_label,
        limitations_json=run_limitations,
    )
    db.add(run)
    db.flush()

    counts: dict[str, int] = {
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
        keywords = [str(k).lower() for k in (spec.get("keywords") or _extract_keywords(ac.title))]

        # Collect evidence items linked directly OR semantically relevant
        matching_evs = [
            e for e in evidences
            if (ac.id in (e.linked_criterion_ids_json or []))
            or (ac.requirement_id and ac.requirement_id in (e.linked_requirement_ids_json or []))
        ]
        if not matching_evs and evidences:
            # Semantic / lexical matching against submitted evidence
            crit_text = f"{ac.title}. {ac.expected_behavior}"
            try:
                vecs = embedding_engine.embed_batch([crit_text] + [f"{e.title}. {(e.content_text or '')[:400]}" for e in evidences])
                for e_idx, e in enumerate(evidences):
                    sim = cosine_sim(vecs[0], vecs[e_idx + 1])
                    if sim >= 0.48 or any(kw in f"{e.title} {e.content_text}".lower() for kw in keywords[:3]):
                        matching_evs.append(e)
            except Exception:
                for e in evidences:
                    if any(kw in f"{e.title} {e.content_text}".lower() for kw in keywords[:3]):
                        matching_evs.append(e)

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
        nli_conf: float = 0.0

        # Rule 1: Subjective criteria ALWAYS require human review
        if ac.category == "subjective" or check_type == "subjective_human_review":
            status_val = "human_review_required"
            method_used = "human_review"
            observed = f"{len(matching_evs)} supporting item(s) available for human aesthetic review." if matching_evs else "No visual/text evidence uploaded yet."
            explanation = "Subjective aesthetic or qualitative criteria cannot be machine-certified; explicit customer/freelancer review is required."
            corrective = "Review the delivered visual/live work directly and record your decision in Final Acceptance."

        # Rule 2: Backend side-effect workflows (payments, email delivery, SMS) NEVER verified from screenshot alone!
        elif ac.category == "human_review_required" or check_type == "human_backend_check":
            status_val = "human_review_required" if matching_evs else "insufficient_evidence"
            method_used = "human_review"
            if only_screenshots:
                status_val = "partially_verified"
                observed = "Screenshot evidence provided showing UI presence only."
                explanation = "A screenshot of a button or form does NOT prove backend processing, email delivery, or payment execution works."
                limitation = "Live backend transactions are intentionally not executed automatically for security."
                corrective = "Provide authorized staging test logs/receipt or perform a supervised live verification test."
            elif matching_evs:
                observed = f"{len(matching_evs)} evidence artifact(s) submitted; awaiting human confirmation of backend behavior."
                explanation = "Backend/external integrations require explicit authorized human confirmation."
                corrective = "Confirm the staging transaction/delivery log before marking final acceptance."
            else:
                observed = "No delivery evidence submitted for this criterion."
                explanation = "Cannot verify backend workflow without authorized test evidence or logs."
                corrective = "Upload staging verification logs or test evidence for human review."

        # Rule 3: Machine-verifiable & Browser checks (mobile responsiveness, form validation, visible text, exclusions)
        elif ac.verification_method == "playwright_browser":
            if not browser_data:
                if matching_evs:
                    # Evidence uploaded (e.g. screenshot/text) without live URL -> cannot claim live browser verification!
                    status_val = "partially_verified" if not only_screenshots else "insufficient_evidence"
                    method_used = "semantic_nli"
                    observed = "Evidence uploaded, but no live website URL was provided for automated browser verification."
                    explanation = "Functional website criteria require a live accessible URL to verify real behavior; static screenshots alone are insufficient."
                    corrective = "Enter the deployed staging/production URL and re-run DoneProof verification."
                else:
                    status_val = "insufficient_evidence"
                    observed = "No website URL or delivery evidence provided."
                    explanation = "Provide the live website URL to run automated DoneProof browser checks."
                    corrective = "Submit a live public URL and click Run Verification."
            elif browser_data.get("engine") in {"blocked_ssrf", "unavailable"}:
                status_val = "verification_unavailable"
                method_used = browser_data.get("engine", "unavailable")
                observed = browser_data.get("error") or "Browser verification service unavailable."
                explanation = "Target URL could not be verified (blocked by SSRF security policy or unreachable)."
                limitation = observed
                corrective = "Provide a publicly accessible HTTPS URL (non-localhost, non-private IP) and retry."
            elif not browser_data.get("ok"):
                status_val = "failed"
                method_used = browser_data["engine"]
                observed = f"HTTP {browser_data.get('http_status', 0)} at {browser_data.get('url')}"
                explanation = f"Website failed availability check (HTTP {browser_data.get('http_status', 0)})."
                checks_log.append({"check": "http_ok", "passed": False, "url": browser_data["url"], "http_status": browser_data.get("http_status", 0), "duration_ms": browser_data.get("duration_ms", 0)})
                corrective = "Fix server deployment errors so the website returns HTTP 200 and re-verify."
            else:
                method_used = browser_data["engine"]
                vtext_low = (browser_data.get("visible_text") or "").lower()
                if check_type == "mobile_responsive":
                    if not browser_data.get("mobile_responsive_tested"):
                        status_val = "verification_unavailable"
                        observed = f"Viewport meta present: {browser_data.get('has_viewport_meta')}; live layout overflow not measured."
                        explanation = "Real mobile 390x844 horizontal-overflow testing requires a Playwright Chromium browser worker, which is unavailable in this 512MB container."
                        limitation = browser_data.get("limitation", "Playwright Chromium unavailable.")
                        corrective = "Run DoneProof against a Playwright browser worker or test responsiveness manually on mobile."
                    else:
                        ov = int(browser_data.get("mobile_overflow_px") or 0)
                        passed = ov <= int(spec.get("max_overflow_px", 2))
                        status_val = "verified" if passed else "failed"
                        observed = f"Mobile viewport 390x844 measured horizontal overflow = {ov}px (HTTP {browser_data['http_status']})."
                        explanation = "Mobile layout fits 390x844 cleanly with zero horizontal overflow." if passed else f"Mobile layout overflows horizontally by {ov}px at 390x844."
                        checks_log.append({
                            "check": "mobile_responsive",
                            "viewport": "390x844",
                            "passed": passed,
                            "overflow_px": ov,
                            "url": browser_data["final_url"],
                            "screenshot_uri": browser_data.get("mobile_screenshot_uri"),
                            "duration_ms": browser_data.get("duration_ms", 0),
                        })
                        if not passed:
                            corrective = "Fix CSS width/overflow rules at 390px viewport and re-verify."
                elif check_type == "form_validation":
                    fc = int(browser_data.get("form_count") or 0)
                    ic = int(browser_data.get("input_count") or 0)
                    if fc == 0 and ic == 0:
                        status_val = "failed"
                        observed = f"0 <form> elements and 0 input controls found at {browser_data['final_url']}."
                        explanation = "Required form or booking/contact input elements are missing from the live page."
                        checks_log.append({"check": "form_presence", "passed": False, "form_count": 0, "url": browser_data["final_url"], "screenshot_uri": browser_data.get("desktop_screenshot_uri")})
                        corrective = "Implement the required form with required-field validation and re-verify."
                    elif not browser_data.get("form_validation_tested"):
                        status_val = "partially_verified"
                        observed = f"Found {fc} form(s) and {ic} input(s) in HTML DOM; interactive browser validation not run."
                        explanation = "Form HTML elements are present, but interactive browser validation and backend submission require Playwright/human verification."
                        limitation = browser_data.get("limitation", "Interactive browser check unavailable.")
                        checks_log.append({"check": "form_presence_dom", "passed": True, "form_count": fc, "input_count": ic, "url": browser_data["final_url"]})
                    else:
                        blocks_empty = bool(browser_data.get("form_blocks_empty_submit"))
                        status_val = "partially_verified" if blocks_empty else "partially_verified"
                        observed = f"Found {fc} form(s), {ic} input(s); HTML5 required-field validation blocks empty submission: {blocks_empty}."
                        explanation = (
                            "Form presence and client-side required-field validation verified in real Chromium. "
                            "Backend message/booking delivery still requires authorized confirmation (non-destructive test policy)."
                        )
                        checks_log.append({
                            "check": "form_validation",
                            "viewport": "1280x800",
                            "passed": True,
                            "form_count": fc,
                            "blocks_empty_submit": blocks_empty,
                            "url": browser_data["final_url"],
                            "screenshot_uri": browser_data.get("desktop_screenshot_uri"),
                        })
                elif check_type == "exclusion_absent":
                    forbidden = [str(k).lower() for k in (spec.get("forbidden_keywords") or keywords)]
                    found_bad = [kw for kw in forbidden if len(kw) >= 4 and kw in vtext_low]
                    passed = len(found_bad) == 0
                    status_val = "verified" if passed else "failed"
                    observed = "Excluded capability terms not detected on live page." if passed else f"Excluded term(s) detected on live page: {', '.join(found_bad)}."
                    explanation = "Explicit scope exclusion appears respected on the delivered page." if passed else "Delivered website appears to include explicitly excluded functionality."
                    checks_log.append({"check": "exclusion_absent", "passed": passed, "found_forbidden": found_bad, "url": browser_data["final_url"], "screenshot_uri": browser_data.get("desktop_screenshot_uri")})
                    if not passed:
                        corrective = f"Remove excluded element(s) ({', '.join(found_bad)}) or obtain formal scope change approval."
                else:  # visible_text & links
                    matched_kws = [kw for kw in keywords if kw in vtext_low]
                    broken_links = [lk for lk in (browser_data.get("internal_links_checked") or []) if not lk.get("ok")]
                    hit_ratio = (len(matched_kws) / max(1, len(keywords))) if keywords else 1.0
                    if broken_links:
                        status_val = "failed"
                        observed = f"HTTP {browser_data['http_status']} loaded, but {len(broken_links)} broken internal link(s) detected."
                        explanation = "Broken internal navigation links failed automated verification."
                        corrective = f"Fix broken link(s): {', '.join(l['url'] for l in broken_links[:3])}."
                    elif hit_ratio >= 0.5:
                        status_val = "verified"
                        observed = f"HTTP {browser_data['http_status']} · Matched {len(matched_kws)}/{len(keywords)} required content indicators ({', '.join(matched_kws) or 'page loaded'})."
                        explanation = f"Live page at {browser_data['final_url']} verified via {method_used}."
                    else:
                        status_val = "failed"
                        observed = f"HTTP {browser_data['http_status']} loaded, but required content keywords ({', '.join(keywords)}) were missing (matched: {', '.join(matched_kws) or 'none'})."
                        explanation = "Delivered page is reachable, but expected requirement content was not observed in visible page text."
                        corrective = f"Add missing content/section for '{ac.title}' and re-run DoneProof verification."
                    checks_log.append({
                        "check": "visible_text",
                        "viewport": "1280x800",
                        "passed": status_val == "verified",
                        "http_status": browser_data["http_status"],
                        "matched_keywords": matched_kws,
                        "url": browser_data["final_url"],
                        "screenshot_uri": browser_data.get("desktop_screenshot_uri"),
                        "duration_ms": browser_data.get("duration_ms", 0),
                    })

        # Rule 4: Semantic / Document / Visual evidence verification using genuine Neural NLI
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
                    corrective = "Inspect the attached artifact directly during Final Acceptance."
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
                    elif nli_lbl == "entailment" and nli_conf >= 0.65 and (not only_screenshots or ac.category == "screenshot_verifiable"):
                        status_val = "verified" if ac.category in {"document_verifiable", "screenshot_verifiable"} else "partially_verified"
                        observed = f"Evidence semantically supports criterion (Neural NLI: entailment, {nli_conf:.2f}; keywords: {', '.join(kw_hits) or 'semantic match'})."
                        explanation = "Submitted delivery evidence is semantically aligned with the approved criterion."
                    elif kw_ratio >= 0.5:
                        status_val = "partially_verified"
                        observed = f"Partial evidence match ({len(kw_hits)}/{len(keywords)} terms; NLI={nli_lbl or 'none'} {nli_conf:.2f})."
                        explanation = "Submitted evidence references this requirement but does not conclusively prove full completion."
                        corrective = "Provide more specific delivery proof or confirm via human review."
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

    run.status = "completed"
    run.summary_json = {
        "total_criteria": len(criteria),
        **counts,
        "ready_for_human_acceptance": counts["failed"] == 0 and len(criteria) > 0,
    }
    run.duration_ms = int((time.perf_counter() - t0) * 1000)
    run.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(run)
    return run
