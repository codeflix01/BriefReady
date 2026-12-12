"""Isolated Remote Playwright Browser Worker for BriefReady DoneProof.

Executes strictly public HTTP(S) verifications inside headless Chromium with:
- Pre-navigation + subresource SSRF IP blocking
- service_workers="block"
- Shared-secret header verification (`X-Worker-Secret`)
- Zero local filesystem or private LAN access
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import socket
from urllib.parse import urlparse

from fastapi import FastAPI, Header, HTTPException
from playwright.async_api import async_playwright
from pydantic import BaseModel, Field

app = FastAPI(title="BriefReady DoneProof Browser Worker", version="1.0.0")
WORKER_SECRET = os.getenv("BROWSER_WORKER_SECRET", "").strip()


def _is_public_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    return not (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or not ip_obj.is_global
    )


def _assert_public_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(status_code=400, detail="Only public http/https URLs are permitted.")
    host = parsed.hostname.lower().strip("[]").rstrip(".")
    if host in {"localhost", "127.0.0.1", "0.0.0.0", "::1", "metadata.google.internal", "169.254.169.254"} or host.endswith(
        (".local", ".internal", ".localhost")
    ):
        raise HTTPException(status_code=400, detail="Private or internal destination blocked (SSRF).")
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail=f"DNS resolution failed: {exc}") from exc
    for info in infos:
        ip_obj = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
        if not _is_public_ip(ip_obj):
            raise HTTPException(status_code=400, detail="Resolved private IP blocked (SSRF).")
    return url


class WorkerVerifyRequest(BaseModel):
    target_url: str = Field(min_length=8, max_length=1024)
    expected_terms: list[str] = Field(default_factory=list)
    viewport_width: int = Field(default=1280, ge=320, le=1920)


@app.get("/health")
def health():
    return {"status": "ok", "service": "doneproof-browser-worker"}


@app.post("/verify")
async def verify_url(
    payload: WorkerVerifyRequest,
    x_worker_secret: str = Header(default=""),
):
    if WORKER_SECRET and not hmac.compare_digest(x_worker_secret, WORKER_SECRET):
        raise HTTPException(status_code=401, detail="Unauthorized browser worker secret.")
    safe_url = _assert_public_url(payload.target_url)

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": payload.viewport_width, "height": 800},
            service_workers="block",
        )
        page = await context.new_page()

        async def _route_guard(route):
            req_url = route.request.url
            if req_url.startswith(("data:", "blob:")):
                await route.continue_()
                return
            try:
                _assert_public_url(req_url)
                await route.continue_()
            except HTTPException:
                await route.abort()

        await page.route("**/*", _route_guard)
        try:
            response = await page.goto(safe_url, wait_until="domcontentloaded", timeout=20000)
            http_status = response.status if response else None
            _assert_public_url(page.url)
            title = await page.title()
            body_text = (await page.inner_text("body"))[:12000]
            forms_count = await page.locator("form").count()
            buttons_count = await page.locator("button, input[type='submit']").count()
            shot_bytes = await page.screenshot(full_page=True)
            shot_sha = hashlib.sha256(shot_bytes).hexdigest()
            return {
                "ok": True,
                "final_url": page.url,
                "http_status": http_status,
                "title": title,
                "body_text": body_text,
                "forms_count": forms_count,
                "buttons_count": buttons_count,
                "screenshot_sha256": shot_sha,
            }
        finally:
            await context.close()
            await browser.close()
