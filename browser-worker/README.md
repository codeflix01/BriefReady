# BriefReady V8 — Isolated DoneProof Browser Verification Worker

Dedicated FastAPI + Playwright Chromium microservice that executes SSRF-guarded, allowlisted multi-viewport (`1280x800`, `768x1024`, `390x844`) verification outside the 512 MB main API container.

## Security Guarantees
- Constant-time `X-Worker-Token` authentication (`DONEPROOF_BROWSER_WORKER_TOKEN`).
- DNS-resolved SSRF defense before navigation and inside `page.route("**/*")` blocking private, loopback, link-local, and cloud metadata (`169.254.169.254`) targets.
- Ephemeral context per job, `accept_downloads=False`, bounded timeout (`<= 28s`), zero arbitrary user/AI JavaScript execution.

## Quick Deploy (Docker / Cloud Run / Fly.io / Railway / >=1GB Host)
```bash
docker build -t briefready-browser-worker ./browser-worker
docker run -p 8080:8080 -e DONEPROOF_BROWSER_WORKER_TOKEN="your-random-32byte-token" briefready-browser-worker
```
Then set `DONEPROOF_BROWSER_WORKER_URL` and `DONEPROOF_BROWSER_WORKER_TOKEN` on the main BriefReady Render backend.

## Alternative Zero-Container Option (Cloudflare Workers Free Tier — 10 min/day)
Create a Cloudflare API token with **Account → Browser Rendering → Edit** permission, then set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` on Render.
