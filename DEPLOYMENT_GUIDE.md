# BriefReady V6 — Public Free-Tier Deployment & Local Startup Guide

> **Honest Deployment Status (Section 17):** Local production builds (`vite build`), Dockerfiles, `render.yaml`, `frontend/vercel.json`, 5 sequential Alembic PostgreSQL migrations, `pip check`, **76/76** backend tests, **15/15** V6 Chrome checks, **25/25** live two-browser sync steps, and clean ZIP extraction startup verification are complete and verified locally. Public HTTPS hosting, live outbound SMTP OTP delivery, and hosted `GEMINI_API_KEY` inference require Team Pookie's external platform credentials (not provisioned on this local machine). No public URL is fabricated.

## Local Quick Start (Windows PowerShell / Launcher)
- **One-Click Launcher:** Double-click `START_BRIEFREADY_V6.bat`.
- **Manual Backend Terminal (PowerShell):**
  ```powershell
  cd backend
  py -3.12 -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  .\.venv\Scripts\alembic.exe upgrade head
  .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
  ```
- **Manual Frontend Terminal (PowerShell):**
  ```powershell
  cd frontend
  npm.cmd install
  npm.cmd run dev
  ```

---

## Measured Memory Footprint & Free-Tier Host Selection

Measured live RSS (`WorkingSet64`) for the V5 backend:
- Python + FastAPI + SQLAlchemy + NetworkX: **140.3 MB**
- + `BAAI/bge-small-en-v1.5` (quantized ONNX): **230.6 MB**
- + `cross-encoder/nli-deberta-v3-xsmall` (quantized ONNX): **428.5 MB**
- + `rapidocr-onnxruntime`: **444.1 MB**

### Two Zero-Cost Cloud Options (No Paid Billing)
1. **Option A (Recommended for Full Local ONNX): Hugging Face Spaces (Docker SDK Free Tier — 16 GB RAM, 2 vCPU)**
   - Runs full local `BAAI/bge-small-en-v1.5` + `DeBERTa-v3-xsmall` + `RapidOCR` (`444.1 MB` RSS) with 36× RAM headroom alongside free-tier `GEMINI_API_KEY` (`gemini-2.5-flash`) + Neon free PostgreSQL!
2. **Option B: Render Free Web Service (512 MB RAM via `render.yaml`)**
   - `render.yaml` sets `BRIEFREADY_DISABLE_NEURAL_MODELS=true` (`~155 MB` RSS, safe within 512 MB!) and runs live reasoning via free-tier `gemini-2.5-flash` + Okapi BM25 + exact-substring grounding while transparently reporting `embedding_is_neural: false` and `nli_is_neural: false` in `/api/ready`.

---

## Step 1 — Free PostgreSQL, Gemini API Key & SMTP Setup
1. **PostgreSQL:** Create a free Neon or Render PostgreSQL database and copy `DATABASE_URL` (`postgresql+psycopg://user:pass@host:5432/dbname`).
2. **Free Hosted LLM:** Create a free `GEMINI_API_KEY` in Google AI Studio (`gemini-2.5-flash`, zero billing).
3. **Free SMTP for Real Email OTP (§15):** Provision Brevo / Resend / Gmail App Password free SMTP credentials (`SMTP_HOST`, `SMTP_PORT=587`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`) and set `REQUIRE_EMAIL_OTP=true`.

## Step 2 — Deploy Backend (`backend/Dockerfile` or `render.yaml`)
Set these environment variables (note: startup `validate_production_secrets()` rejects any default `dev-only-*` `SECRET_KEY` when `APP_ENV=production`):
```text
APP_ENV=production
DATABASE_URL=postgresql+psycopg://...
SECRET_KEY=<generate 48-byte random string>
LLM_PROVIDER=gemini
LLM_MODEL=gemini-2.5-flash
GEMINI_API_KEY=<your-free-gemini-key>
BRIEFREADY_DISABLE_NEURAL_MODELS=false   # set "true" on 512 MB Render Free; "false" on 16 GB HF Spaces
SMTP_HOST=<smtp-host>
SMTP_PORT=587
SMTP_USER=<smtp-user>
SMTP_PASSWORD=<smtp-password>
SMTP_FROM=<verified-sender-email>
REQUIRE_EMAIL_OTP=true
FRONTEND_URL=https://<your-vercel-domain>
BACKEND_URL=https://<your-backend-domain>
CORS_ORIGINS=https://<your-vercel-domain>
INVITATION_EXPIRY_HOURS=72
MAX_UPLOAD_MB=10
```
`backend/Dockerfile` automatically runs `alembic upgrade head` (all 5 revisions) before starting `uvicorn`.

## Step 3 — Deploy Frontend (Vercel via `frontend/vercel.json`)
1. Import the GitHub repo with Root Directory = `frontend`, Build Command = `npm run build`, Output Directory = `dist`.
2. Set `VITE_API_BASE_URL=https://<your-backend-domain>` (`frontend/src/services/api.ts` includes a production safety guard preventing any hosted build from calling `localhost`).

## Step 4 — Unauthenticated Judge Verification Checklist
1. Open `https://<your-vercel-domain>` in an **incognito browser**.
2. Verify `GET https://<your-backend-domain>/api/ready` shows `"version": "6.0.0"`, `"database": "connected"`, `"multimodal": {"ocr_ready": true, "whisper_audio_ready": true, "url_extraction_ssrf_protected": true}`, `"email_otp_delivery": {"configured": true, "mode": "smtp_live"}`, and honest neural/LLM modes.
3. Run Guest Workflow A (no login, no user API key) on an unfamiliar request and verify exact source highlights.
4. Register Freelancer, create project, generate BriefSync invite link (confirm public `https://` URL, not `localhost`), accept in second incognito browser with real Email OTP, complete AlignAI Expectation Twin & Neutral Mediator, and verify mutual approval updates structured requirements without mutating Approved Brief v1.
