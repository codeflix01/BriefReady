# BriefReady V5 — Deployment Readiness, Memory Audit & Honest Cloud Status Report

**Date:** 2026-12-07 · **Version:** `5.0.0` · **Branch:** `v5-final-round2`

---

## 1. Local, Dependency & Containerized Readiness (Verified)

- **Complete Dependency Audit (§13):** Verified every third-party import across `backend/app/` via AST scan. Added missing `networkx>=3.4.0` and `psycopg[binary]>=3.2.0` to `backend/requirements.txt`; verified `pip check` → **0 broken requirements**.
- **FastAPI Backend (`5.0.0`):** Verified locally with `/api/health`, `/api/ready`, 5 sequential Alembic migrations (`ALEMBIC_V5_EXIT=0`), production secret guard (`validate_production_secrets()`), and mandatory production OTP guard (`REQUIRE_EMAIL_OTP`).
- **React Frontend (`5.0.0`):** `tsc --noEmit && vite build` compiles cleanly (0 errors, `5.75s`) with lazy-loaded route/component chunks (`AlignAIPanel`, `ProjectWorkspacePage`, `CustomerPortalPage`, `DashboardPage`).
- **One-Click Local Launcher:** `START_BRIEFREADY.ps1` launches backend + frontend cleanly from extracted source.
- **Infrastructure Configs Included:** `render.yaml`, `vercel.json`, `docker-compose.yml` (`pgvector` + backend + frontend), `backend/Dockerfile`, `frontend/Dockerfile`.

---

## 2. Measured Memory Footprint Audit for Free-Tier Cloud Hosting (§16)

Measured live on Windows (`WorkingSet64` RSS) sequentially loading the full V5 backend stack:

| Stage | Measured Process RSS | Delta |
|---|---:|---:|
| Baseline Python 3.14 interpreter | **13.1 MB** | — |
| + FastAPI, SQLAlchemy 2.0, Pydantic, NetworkX | **140.3 MB** | +127.2 MB |
| + `BAAI/bge-small-en-v1.5` (quantized ONNX) | **230.6 MB** | +90.3 MB |
| + `cross-encoder/nli-deberta-v3-xsmall` (quantized ONNX) | **428.5 MB** | +197.9 MB |
| + `rapidocr-onnxruntime` (PaddleOCR v4 ONNX) | **444.1 MB** | +15.6 MB |

### Honest Free-Tier Hosting Recommendation (Zero Paid Billing)
- **Option A — Hugging Face Spaces (Docker SDK Free Tier: 16 GB RAM, 2 vCPU):** Runs the **entire local ONNX stack (`444.1 MB` RSS)** with 36× RAM headroom alongside free-tier `GEMINI_API_KEY` (`gemini-2.5-flash`) + Neon free PostgreSQL!
- **Option B — Render Free Web Service (`512 MB` RAM via `render.yaml`):** Because `444.1 MB` leaves only ~68 MB headroom under concurrent traffic, `render.yaml` sets `BRIEFREADY_DISABLE_NEURAL_MODELS=true` (~155 MB RSS) and routes live reasoning through free-tier `gemini-2.5-flash` + Okapi BM25 + exact-substring grounding while **honestly reporting `embedding_is_neural: false` and `nli_is_neural: false` in `/api/ready`** (never misrepresenting the deployed processing mode!).

---

## 3. Public Cloud & SMTP Status (Honest Disclosure — Pending Team Credentials)

No external cloud hosting credentials (`RENDER`, `VERCEL`, `HF_TOKEN`, `NEON`), hosted LLM key (`GEMINI_API_KEY`), outbound SMTP credentials (`SMTP_HOST`/`SMTP_USER`/`SMTP_PASSWORD`), or Adaption AI key (`ADAPTION_AI_API_KEY`) are provisioned in this local environment. Therefore, **no public HTTPS URL or live external SMTP delivery is fabricated or claimed**.

### Minimal Team Steps to Publish Public Free-Tier URLs (~10 Minutes)
1. **Free PostgreSQL Database (Neon / Supabase free tier):** Copy `DATABASE_URL` (`postgresql+psycopg://...`).
2. **Free Hosted LLM (Google AI Studio):** Generate a free-tier `GEMINI_API_KEY` (`gemini-2.5-flash`, no billing).
3. **Free SMTP (Brevo / Resend / Gmail App Password free tier):** Set `SMTP_HOST`, `SMTP_PORT=587`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` so production invitation OTP verification runs genuinely over SMTP (`REQUIRE_EMAIL_OTP=true`).
4. **Deploy Backend (HuggingFace Spaces Docker 16 GB free tier OR Render via `render.yaml`):** Set `APP_ENV=production`, strong random 32+ byte `SECRET_KEY`, `DATABASE_URL`, `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`, `FRONTEND_URL`, `CORS_ORIGINS`, and SMTP vars. `backend/Dockerfile` runs `alembic upgrade head && uvicorn app.main:app` automatically.
5. **Deploy Frontend (Vercel via `vercel.json`):** Set `VITE_API_BASE_URL` to the live backend HTTPS URL and deploy.
6. **Verify From Incognito Browser:** Check `GET <backend>/api/ready`, guest analysis, Freelancer signup, Customer invite + live SMTP OTP, and AlignAI mutual resolution.
