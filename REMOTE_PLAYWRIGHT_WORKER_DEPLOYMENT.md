# DoneProof Isolated Remote Playwright Browser Worker Deployment Guide

Interactive Playwright verification (`verification_mode="playwright_url"`) is packaged in `browser-worker/` as an isolated stateless HTTP microservice so the main Render API server remains strictly within its 512 MB memory ceiling.

## Security Architecture

- **`browser-worker/app.py`:** Launches headless Chromium per request with `service_workers="block"`, validates pre-navigation URLs, and intercepts every subresource request via `page.route("**/*", ...)` to block loopback, private LAN, link-local, and cloud metadata endpoints.
- **Mutual Shared Secret (`X-Worker-Secret`):** Rejects unauthenticated requests when `BROWSER_WORKER_SECRET` is configured.
- **Honest Fallback:** When `BROWSER_WORKER_URL` is unset on the main FastAPI backend, interactive UI checks strictly report `verification_unavailable` rather than claiming Playwright verification passed.

## Container Build & Run (Example)

```powershell
cd browser-worker
docker build -t briefready-browser-worker .
docker run -p 8080:8080 -e BROWSER_WORKER_SECRET="replace-with-32byte-random-secret" briefready-browser-worker
```

## Main Backend Environment Configuration

```env
BROWSER_WORKER_URL=https://your-worker-service-url.example
BROWSER_WORKER_SECRET=replace-with-same-32byte-random-secret
BROWSER_WORKER_TIMEOUT_SECONDS=45
```
