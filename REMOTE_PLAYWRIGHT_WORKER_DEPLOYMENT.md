# BriefReady V9 — Remote Interactive Playwright Worker Deployment Guide

> **Truthfulness Note:** Cloudflare `/snapshot` renders a remote headless desktop DOM + screenshot only; it is **NOT** equivalent to full interactive multi-viewport Playwright execution (`form checkValidity()`, mobile `390x844` / tablet `768x1024` `scrollWidth` overflow, internal link checks, pre-connection `--host-resolver-rules` + `server_addr()` verification). Deploy `browser-worker/` on any `>= 1 GB RAM` Docker host below for full Gate F DoneProof interactive verification.

## 1. Option A — Deploy Isolated Playwright Worker (`>= 1 GB` Container Host: Cloud Run / Fly.io / Railway / VPS)

```bash
cd browser-worker
docker build -t briefready-browser-worker:9.0.0 .
```

Generate a strong shared secret:
```bash
python -c "import secrets; print(secrets.token_urlsafe(36))"
```

Configure the container environment variables:
- `APP_ENV=production`
- `DONEPROOF_BROWSER_WORKER_TOKEN=<your-strong-shared-secret>`
- `DONEPROOF_WORKER_MAX_CONCURRENCY=2`
- `PORT=8080`

Connect it to the existing `briefready-api` service on Render (no code changes needed):
- `DONEPROOF_BROWSER_WORKER_URL=https://<your-worker-domain>`
- `DONEPROOF_BROWSER_WORKER_TOKEN=<same-strong-shared-secret>`

Verify runtime activation:
- `GET https://briefready-api-2hy9.onrender.com/api/ready` reports:
  `"engine": "remote_playwright_worker"`, `"chromium_available": true`.

## 2. Security Controls Built Into `browser-worker/app.py` (`v9.0.0`)
1. Constant-time `X-Worker-Token` authentication (`401` on invalid/missing token).
2. Pre-connection SSRF & DNS-rebinding prevention: resolves hostname once, blocks private/loopback/link-local/metadata/octal/hex/decimal/IPv6-mapped IPv4 ranges, and locks Chromium DNS resolution via `--host-resolver-rules=MAP <host> <pinned_public_ip>`.
3. Subresource/redirect interception (`page.route('**/*', _guard_route)`) + post-connect `response.server_addr()` validation.
4. `BoundedSemaphore(2)` concurrency guard, `accept_downloads=False`, and allowlisted structural assertions only.
