"""BriefReady V9 — Hardened Isolated Production Browser Verification Worker (DoneProof).

Dedicated FastAPI + Playwright Chromium microservice designed to run outside the 512 MB
main API container (e.g., on a >= 1 GB RAM worker host, Cloud Run, Fly.io, Railway, or
self-hosted Docker).

V9 Security & Reliability Guarantees:
- Constant-time HMAC/token authentication (`X-Worker-Token`).
- Strict SSRF + DNS-rebinding + alternate-IP-encoding defense:
  - Rejects octal/hex/decimal integer IPv4 encodings (`0177.0.0.1`, `0x7f000001`, `2130706433`).
  - Unwraps IPv6-mapped IPv4 (`::ffff:127.0.0.1`) before checking private/loopback/link-local/reserved.
  - Validates EVERY resolved IP via `socket.getaddrinfo()` BEFORE navigation, inside `page.route('**/*', ...)`,
    AND validates the ACTUAL connected peer IP via `response.server_addr()` AFTER navigation!
- Bounded concurrency semaphore (`MAX_CONCURRENT_JOBS=2`) preventing OOM / resource exhaustion.
- `accept_downloads=False`, isolated ephemeral BrowserContext per job, bounded timeout (<= 28s).
- Allowlisted structured assertions ONLY (Desktop/Tablet/Mobile layout overflow, form validation,
  interactive buttons/tabs/search controls, same-origin link liveness, soft-404, payment DOM signatures)
  — ZERO arbitrary user/AI JavaScript execution.
"""

from __future__ import annotations

import base64
import hmac
import ipaddress
import os
import re
import socket
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(title="BriefReady DoneProof Isolated Browser Worker", version="9.0.0")

WORKER_TOKEN = os.getenv("DONEPROOF_BROWSER_WORKER_TOKEN", "").strip()
ALLOW_TEST_LOCALHOST = (
    os.getenv("DONEPROOF_ALLOW_TEST_LOCALHOST", "").lower() in {"1", "true", "yes"}
    and os.getenv("APP_ENV", "production").lower() != "production"
)
MAX_CONCURRENT_JOBS = max(1, int(os.getenv("DONEPROOF_WORKER_MAX_CONCURRENCY", "2")))
_JOB_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_JOBS)

_SOFT_404_RE = re.compile(
    r"\b(?:404\s*(?:error|not\s*found)?|page\s+not\s+found|cannot\s+be\s+found|"
    r"doesn['’]?t\s+exist|does\s+not\s+exist|nothing\s+here|sorry,?\s+we\s+couldn['’]?t\s+find)\b",
    re.IGNORECASE,
)
_PAYMENT_SIG_RE = re.compile(
    r"(?:js\.stripe\.com|checkout\.stripe\.com|paypal\.com/sdk|checkout\.razorpay\.com|"
    r"braintreegateway|squareupsandbox|squareup\.com/payments|data-stripe|card[-_]?number|"
    r"cvv|cvc|credit[-_\s]?card\s+checkout|pay\s+now\s+with\s+card)",
    re.IGNORECASE,
)
_NUMERIC_HOST_RE = re.compile(r"^(?:0x[0-9a-f]+|\d+|0[0-7]+(?:\.[0-7]+)*)$", re.IGNORECASE)


def _require_worker_auth(x_worker_token: Optional[str] = Header(default=None)) -> None:
    if not WORKER_TOKEN:
        raise HTTPException(status_code=503, detail="Worker token is not configured on this browser worker.")
    if not x_worker_token or not hmac.compare_digest(x_worker_token.strip(), WORKER_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Worker-Token.")


def _assert_public_ip(ip_str: str, context_label: str) -> None:
    cleaned = (ip_str or "").strip().split("%")[0].strip("[]")
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid IP address ({cleaned}) for {context_label}.") from exc
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Blocked non-public IP destination ({ip_obj}) for {context_label}.",
        )


def validate_ssrf_safe_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only http/https URLs are permitted.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Embedded URL credentials are not permitted.")
    host = (parsed.hostname or "").strip().lower().strip("[]")
    if not host:
        raise HTTPException(status_code=400, detail="Missing hostname.")
    if ALLOW_TEST_LOCALHOST and host in {"127.0.0.1", "localhost"}:
        return url
    if host in {"localhost", "metadata.google.internal", "metadata", "169.254.169.254", "0.0.0.0"} or host.endswith(
        (".local", ".internal", ".localhost")
    ):
        raise HTTPException(status_code=400, detail=f"Blocked unsafe host: {host}")

    # Reject alternate numeric IP encodings (decimal integer, hex, octal dotted quads like 0177.0.0.1)
    if _NUMERIC_HOST_RE.match(host) or any(part.startswith(("0x", "0X")) or (len(part) > 1 and part.startswith("0") and part.isdigit()) for part in host.split(".")):
        raise HTTPException(status_code=400, detail=f"Blocked obfuscated/alternate numeric IP host: {host}")

    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail=f"DNS resolution failed for {host}: {exc}") from exc

    if not infos:
        raise HTTPException(status_code=400, detail=f"No DNS records resolved for {host}.")

    for _fam, _type, _proto, _canon, sockaddr in infos:
        _assert_public_ip(sockaddr[0], host)
    return url


def _pinned_host_resolver_rule(raw_url: str) -> Optional[str]:
    """Resolve hostname ONCE to a verified public IP and return a Chromium `--host-resolver-rules` MAP rule
    so Chromium CANNOT perform a second DNS lookup (pre-connection DNS-rebinding prevention!)."""
    parsed = urlparse((raw_url or "").strip())
    host = (parsed.hostname or "").strip().lower().strip("[]")
    if not host or (ALLOW_TEST_LOCALHOST and host in {"127.0.0.1", "localhost"}):
        return None
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    if not infos:
        return None
    pinned = infos[0][4][0].split("%")[0]
    _assert_public_ip(pinned, host)
    return f"MAP {host} {pinned}"


class BrowserVerifyRequest(BaseModel):
    target_url: str = Field(..., min_length=8, max_length=2048)
    required_paths: list[str] = Field(default_factory=list, max_length=5)
    check_viewports: bool = True
    capture_screenshots: bool = True
    timeout_ms: int = Field(default=15000, ge=3000, le=28000)


@app.get("/health")
def health():
    return {
        "status": "ok",
        "service": "briefready-doneproof-browser-worker",
        "version": "9.0.0",
        "max_concurrent_jobs": MAX_CONCURRENT_JOBS,
    }


@app.post("/verify", dependencies=[Depends(_require_worker_auth)])
def run_browser_verify(payload: BrowserVerifyRequest) -> dict[str, Any]:
    exec_id = f"bw-{uuid.uuid4().hex[:12]}"
    t0 = time.perf_counter()
    safe_url = validate_ssrf_safe_url(payload.target_url)

    acquired = _JOB_SEMAPHORE.acquire(timeout=4.0)
    if not acquired:
        raise HTTPException(status_code=429, detail="Browser worker at maximum concurrent job capacity. Retry shortly.")

    try:
        from playwright.sync_api import sync_playwright

        launch_args = ["--disable-dev-shm-usage", "--no-sandbox", "--disable-gpu", "--disable-extensions"]
        resolver_rule = _pinned_host_resolver_rule(safe_url)
        if resolver_rule:
            launch_args.append(f"--host-resolver-rules={resolver_rule}")

        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(
                    headless=True,
                    args=launch_args,
                )
            except Exception:
                browser = p.chromium.launch(
                    channel="chrome",
                    headless=True,
                    args=[a for a in launch_args if a != "--disable-gpu"],
                )

            blocked_requests: list[str] = []

            def _guard_route(route):
                req_url = route.request.url
                if req_url.startswith(("data:", "blob:", "about:")):
                    route.continue_()
                    return
                try:
                    validate_ssrf_safe_url(req_url)
                    route.continue_()
                except Exception:
                    blocked_requests.append(req_url[:160])
                    route.abort("blockedbyclient")

            # 1. Desktop 1280x800
            d_ctx = browser.new_context(viewport={"width": 1280, "height": 800}, accept_downloads=False)
            page = d_ctx.new_page()
            page.set_default_timeout(payload.timeout_ms)
            page.route("**/*", _guard_route)

            resp = page.goto(safe_url, wait_until="domcontentloaded", timeout=payload.timeout_ms)
            page.wait_for_timeout(650)

            # Post-navigation DNS-rebinding defense: verify actual connected peer IP!
            if resp is not None and not ALLOW_TEST_LOCALHOST:
                try:
                    srv_addr = resp.server_addr()
                    if srv_addr and srv_addr.get("ipAddress"):
                        _assert_public_ip(str(srv_addr["ipAddress"]), f"connected peer for {page.url}")
                except HTTPException:
                    d_ctx.close()
                    browser.close()
                    raise
                except Exception:
                    pass

            final_url = validate_ssrf_safe_url(page.url)
            http_status = resp.status if resp else 0
            title = (page.title() or "").strip()
            raw_html = (page.content() or "")[:200000]
            visible_text = (page.inner_text("body") or "")[:18000]
            h1_text = " ".join(page.locator("h1").all_inner_texts()[:3]).strip()
            soft_404 = bool(
                (http_status == 200 and (_SOFT_404_RE.search(f"{title} {h1_text}") or (len(visible_text.strip()) < 300 and _SOFT_404_RE.search(visible_text))))
                or len(visible_text.strip()) < 25
            )
            has_nav = page.locator("nav, header").count() > 0
            nav_links_count = page.locator("nav a, header a").count()
            desktop_overflow_px = int(
                page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)") or 0
            )

            # Allowlisted interactive controls inspection (non-destructive)
            interactive_summary = page.evaluate(
                """() => {
                    const buttons = Array.from(document.querySelectorAll('button, [role="button"], a.btn, input[type="submit"]'))
                        .filter(el => el.offsetParent !== null).length;
                    const searchInputs = document.querySelectorAll('input[type="search"], input[placeholder*="search" i], [role="searchbox"]').length;
                    const tabsOrFilters = document.querySelectorAll('[role="tab"], [role="tablist"], select, [data-filter]').length;
                    const dialogs = document.querySelectorAll('dialog, [role="dialog"], [aria-modal="true"]').length;
                    return { visible_buttons: buttons, search_controls: searchInputs, tabs_or_filters: tabsOrFilters, dialog_elements: dialogs };
                }"""
            ) or {}

            # Structured 7-state form inspection (non-destructive)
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
            if form_count > 0:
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

            payment_signatures = sorted(set(m.group(0)[:60] for m in _PAYMENT_SIG_RE.finditer(raw_html)))

            # Same-origin internal links (bounded <= 6)
            base_host = urlparse(final_url).netloc
            hrefs = page.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href')).slice(0, 24)") or []
            internal_links_checked: list[dict[str, Any]] = []
            seen_links: set[str] = set()
            for href in hrefs:
                if not href or str(href).startswith(("#", "mailto:", "tel:", "javascript:")):
                    continue
                abs_u = urljoin(final_url, str(href))
                if urlparse(abs_u).netloc == base_host and abs_u not in seen_links and len(seen_links) < 6:
                    seen_links.add(abs_u)
                    try:
                        validate_ssrf_safe_url(abs_u)
                        lr = page.request.get(abs_u, timeout=6000)
                        ltxt = (lr.text() or "")[:2000] if lr.status == 200 else ""
                        l_soft404 = lr.status == 200 and bool(_SOFT_404_RE.search(ltxt)) and len(ltxt) < 1200
                        internal_links_checked.append({
                            "url": abs_u,
                            "status": lr.status,
                            "ok": (200 <= lr.status < 400) and not l_soft404,
                            "soft_404": l_soft404,
                        })
                    except Exception as le:
                        internal_links_checked.append({"url": abs_u, "status": 0, "ok": False, "error": str(le)[:100]})

            desktop_shot_uri = None
            if payload.capture_screenshots:
                shot_bytes = page.screenshot(type="jpeg", quality=55, full_page=False)
                desktop_shot_uri = "data:image/jpeg;base64," + base64.b64encode(shot_bytes).decode("ascii")
            d_ctx.close()

            # 2. Tablet 768x1024 + Mobile 390x844 viewports
            tablet_overflow_px = None
            mobile_overflow_px = None
            mobile_shot_uri = None
            if payload.check_viewports:
                t_ctx = browser.new_context(viewport={"width": 768, "height": 1024}, accept_downloads=False)
                t_page = t_ctx.new_page()
                t_page.set_default_timeout(payload.timeout_ms)
                t_page.route("**/*", _guard_route)
                t_page.goto(safe_url, wait_until="domcontentloaded", timeout=payload.timeout_ms)
                t_page.wait_for_timeout(350)
                tablet_overflow_px = int(
                    t_page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)") or 0
                )
                t_ctx.close()

                m_ctx = browser.new_context(viewport={"width": 390, "height": 844}, accept_downloads=False)
                m_page = m_ctx.new_page()
                m_page.set_default_timeout(payload.timeout_ms)
                m_page.route("**/*", _guard_route)
                m_page.goto(safe_url, wait_until="domcontentloaded", timeout=payload.timeout_ms)
                m_page.wait_for_timeout(400)
                mobile_overflow_px = int(
                    m_page.evaluate("() => Math.max(0, document.documentElement.scrollWidth - window.innerWidth)") or 0
                )
                if payload.capture_screenshots:
                    m_shot = m_page.screenshot(type="jpeg", quality=50, full_page=False)
                    mobile_shot_uri = "data:image/jpeg;base64," + base64.b64encode(m_shot).decode("ascii")
                m_ctx.close()

            browser.close()

        return {
            "ok": (200 <= http_status < 400) and not soft_404,
            "engine": "remote_playwright_worker",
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
            "nav_links_count": nav_links_count,
            "interactive_controls": interactive_summary,
            "form_count": form_count,
            "input_count": input_count,
            "required_inputs": required_inputs,
            "form_validation_tested": form_count > 0,
            "form_blocks_empty_submit": form_details["invalid_input_rejected"],
            "form_details": form_details,
            "payment_dom_signatures": payment_signatures,
            "desktop_overflow_px": desktop_overflow_px,
            "tablet_overflow_px": tablet_overflow_px,
            "mobile_overflow_px": mobile_overflow_px,
            "mobile_responsive_tested": payload.check_viewports,
            "viewports_tested": ["1280x800", "768x1024", "390x844"] if payload.check_viewports else ["1280x800"],
            "internal_links_checked": internal_links_checked,
            "blocked_unsafe_requests": blocked_requests[:10],
            "desktop_screenshot_uri": desktop_shot_uri,
            "mobile_screenshot_uri": mobile_shot_uri,
            "duration_ms": int((time.perf_counter() - t0) * 1000),
        }
    finally:
        _JOB_SEMAPHORE.release()
