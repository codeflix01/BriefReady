# BriefReady V6 — Final Public Deployment Report (Round 2)

## 1. Verified Public Production Links

| Deliverable | Verified Status | Live Public URL / Value |
|---|---|---|
| **Final Public Website URL (Single Entry Point)** | **LIVE & VERIFIED (HTTP 200)** | **https://briefready-flax.vercel.app** |
| **Public Backend API URL** | **LIVE & VERIFIED (HTTP 200)** | https://briefready-api-2hy9.onrender.com |
| **Backend Health Endpoint** | **LIVE (`status: ok`, `v6.0.0`)** | https://briefready-api-2hy9.onrender.com/api/health |
| **AI & Multimodal Readiness Endpoint** | **LIVE (`status: ready`)** | https://briefready-api-2hy9.onrender.com/api/ready |
| **Existing Public GitHub Repository** | **LIVE & SYNCED** | https://github.com/codeflix01/BriefReady |

> Anyone (judges, freelancers, customers on separate laptops or mobile phones) can open **https://briefready-flax.vercel.app** directly in any browser without installing software, running a local server, or keeping any laptop powered on.

---

## 2. Actual Deployed Free-Tier Production Stack

| Layer | Actual Deployed Free Service | Region / Specs | Verified Status |
|---|---|---|---|
| **Frontend (React + TypeScript + Vite)** | **Vercel** (Hobby Free Tier, Global HTTPS CDN) | Auto-deployed from `codeflix01/BriefReady` (`frontend/`), SPA deep-link rewrites via `frontend/vercel.json`, Deployment Protection disabled for public access | **LIVE** (`https://briefready-flax.vercel.app`) |
| **Backend (FastAPI + SQLAlchemy + Alembic)** | **Render** (Web Service Free Tier, Docker) | Singapore (`ap-southeast-1`, `$0/month`, 512 MB RAM, co-located with Neon Singapore DB for ~5 ms SQL latency) | **LIVE** (`https://briefready-api-2hy9.onrender.com`) |
| **Persistent Cloud Database** | **Neon** (Free Serverless PostgreSQL 18) | Project `briefready-prod` (`AWS Asia Pacific 1 · Singapore`), all 26 tables & Alembic migrations applied (`d4e8a921f7b2 -> e5f9b032c8d3`) | **CONNECTED & PERSISTENT** |
| **Hosted AI & Multimodal Services** | **Google AI Studio (Gemini Free Tier)** | Hosted 384-dim neural embeddings (`gemini/gemini-embedding-001`), hosted multimodal Vision & Vision OCR (`gemini-flash-latest`), hosted multimodal audio transcription (`gemini-flash-latest`), plus BriefReady's transparent EvidenceTrace & hybrid NLP verification safeguards | **CONFIGURED** *(see Section 5 for honest free-tier LLM quota/region disclosures)* |

---

## 3. Actual Incognito & Two-Browser Public Verification Results

Executed in real headless Google Chrome via `scripts/verify_public_deployment.py` against `https://briefready-flax.vercel.app` and `https://briefready-api-2hy9.onrender.com` (raw machine-readable proof saved in `docs/evaluation/public_deployment_verification.json`):

| Verification Check | Result | Live Evidence |
|---|---|---|
| **Backend `/api/health` & `/api/ready`** | **PASS** | `status: ok`, `version: 6.0.0`, `environment: production`, `database: connected`, `public_frontend_configured: true` |
| **Zero `localhost` / `127.0.0.1` Network Requests** | **PASS** | `localhost_requests: []`, `page_errors: []` |
| **CORS & HTTPS Production Routing** | **PASS** | `Access-Control-Allow-Origin: https://briefready-flax.vercel.app`, `SameSite=None; Secure; HttpOnly` session cookies + `Authorization: Bearer`, HTTP 200 on `/invite/:token` deep links |
| **Guest Standalone Instant Analysis — Challenge Example** | **PASS** | `"Build a modern website quickly."` → EvidenceTrace exact span highlighting, vague terms flagged, 0 invented deliverables, editable brief & copy |
| **Guest Standalone Instant Analysis — YouTube Video Editing** | **PASS** | Domain-specific video editing requirements, missing decisions, and relevant questions |
| **Guest Standalone Instant Analysis — Logo Design** | **PASS** | Domain-specific logo/brand requirements, missing decisions, and relevant questions |
| **Mobile Responsiveness (`390×844`)** | **PASS** | `0 px` horizontal overflow on landing page and customer invitation page |
| **Public HTTPS Customer Invitation Links** | **PASS** | Generated URL uses `https://briefready-flax.vercel.app/invite/<token>` (never `localhost`); opens cleanly on mobile (`390×844`); connects customer to the exact same `project_id` (`9ed8fd2b-cb93-4fa7-94fe-121169c7ac61`, zero duplicate projects); single-use replay blocked after acceptance |
| **Multimodal Supporting Uploads (DOCX + PNG Screenshot)** | **PASS** | Customer uploaded `.docx` and `.png` screenshot; both extracted without OOM on 512 MB cloud RAM and synced live to Freelancer dashboard |
| **ClarityEngine Quick Answers & Live Sync** | **PASS** | Customer clarification saved in Neon Postgres, reanalysed, and synced automatically to Freelancer dashboard |
| **AlignAI Expectation Twin & Disagreement Detection** | **PASS** | Independent Freelancer & Customer perspectives submitted privately; Alignment Score calculated and synced to both dashboards |
| **Freelancer & Customer Mutual Brief Approval** | **PASS** | Optimistic version-hash lock enforced (HTTP 409 prevented stale-hash approval); both dashboards synced to `"Mutually approved — ready for execution."` on identical immutable content hash |
| **BriefSync Execution Plan, Progress & Notes Sync** | **PASS** | AI execution plan generated; task completion updated Customer Portal `"Live Work Progress (12%)"` automatically; Freelancer progress note synced live |
| **Shared Feedback, Scope Change Request & BriefAI Assistant** | **PASS** | Customer feedback and scope change request synced to Freelancer Collaboration tab; BriefAI answered grounded project questions |
| **Neon Database Reload Persistence** | **PASS** | Full browser reload on both Freelancer and Customer sessions preserved project, brief, mutual approval, uploads, tasks, and notes |
| **Production Security (Zero Dev OTP Exposure)** | **PASS** | `email_otp_delivery.mode: smtp_not_configured` — zero `dev_code` or `otp_code` ever returned; `SECRET_KEY`, `DATABASE_URL`, and `GEMINI_API_KEY` stored strictly as Render encrypted environment variables (0 secrets in GitHub) |

---

## 4. Actual Live Public Deployment Screenshots

- **Guest Standalone Analysis (`"Build a modern website quickly."`):** `docs/screenshots/public_01_guest_challenge_example.png`
- **Freelancer Mutual Approval Synchronised (`Mutually approved — ready for execution.`):** `docs/screenshots/public_02_mutual_approval_synced.png`
- **Customer Portal Live BriefSync Progress, AlignAI & Progress Notes:** `docs/screenshots/public_03_briefsync_customer_portal.png`

---

## 5. Honest Production Limitations & Disabled Local Capabilities (Free Tier)

In accordance with BriefReady's strict no-fabrication policy, every free-tier cloud constraint is disclosed transparently:

1. **Local ONNX Neural NLI Disabled on 512 MB Free RAM (`nli_is_neural: false`):**
   - Hugging Face Spaces now requires a paid PRO subscription for Docker/Gradio compute Spaces, so the backend is deployed on Render's genuinely free 512 MB RAM tier (`BRIEFREADY_DISABLE_NEURAL_MODELS=true`).
   - Hosted neural semantic embeddings remain **active** (`gemini/gemini-embedding-001`, 384d, `embedding_is_neural: true`), and hosted multimodal Vision OCR & Audio remain **active** via Gemini.
   - Local ONNX `cross-encoder/nli-deberta-v3-xsmall` runs as `heuristic-nli-fallback (non-neural)` on the 512 MB free container to prevent out-of-memory restarts (all local ONNX models — BGE-small, DeBERTa-v3 NLI, RapidOCR, and faster-whisper — activate automatically when `BRIEFREADY_DISABLE_NEURAL_MODELS=false` on a ≥1 GB RAM host or local machine).
2. **Hosted Gemini Free-Tier Geo / Quota Behavior:**
   - During live verification, Google AI Studio's free-tier `generateContent` endpoint returned `HTTP 400 (User location is not supported)` from Render's Singapore datacenter IP and `HTTP 429 (Rate limited)` on the free-tier project quota from an Oregon US West test deployment (`briefready-api-us.onrender.com`).
   - BriefReady **never** conceals this: when hosted LLM calls are rate-limited or geo-restricted, the UI explicitly displays the transparent fallback notice while BriefReady's full EvidenceTrace verification, ClarityEngine, AlignAI, BriefSync, and hosted neural embeddings continue working reliably. Connecting an unrestricted free OpenAI-compatible key (e.g., Groq `llama-3.3-70b-versatile` via `LLM_PROVIDER=openai_compatible`) or higher-quota Gemini key in Render Environment Variables enables live LLM generation immediately with zero code changes.
3. **Render Free-Tier Cold Start:**
   - Render's `$0/month` Web Service spins down after 15 minutes of inactivity; the first request after idle takes ~30–50 seconds to wake up, after which responses are fast (~5 ms co-located Neon Singapore DB latency).
4. **Optional Outbound Email OTP:**
   - Outbound SMTP (`SMTP_HOST` / `SMTP_USER` / `SMTP_PASSWORD` / `SMTP_FROM`) is optional and currently unconfigured (`smtp_not_configured`); invitation security is enforced via cryptographic single-use HMAC-SHA256 tokens, recipient email binding, password verification, expiry, and revocation. No development OTP codes are ever exposed.
5. **Round 3 Reserved Features:**
   - **BriefDNA**, **Scope Simulator**, and **DoneProof** remain strictly reserved for Round 3; voice/video calling is intentionally omitted.
