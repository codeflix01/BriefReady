# BriefReady V6 — Final Public Deployment Report (Round 2)

## 1. Verified Public Production Links

| Deliverable | Verified Status | Live Public URL / Value |
|---|---|---|
| **Final Submission Website URL (Single Entry Point)** | **LIVE & VERIFIED (HTTP 200)** | **https://briefready-flax.vercel.app** |
| **Public Backend API URL** | **LIVE & VERIFIED (HTTP 200)** | https://briefready-api-2hy9.onrender.com |
| **Backend Health Endpoint** | **LIVE (`status: ok`, `v6.0.0`)** | https://briefready-api-2hy9.onrender.com/api/health |
| **AI & Neural Readiness Endpoint** | **LIVE (`status: ready`)** | https://briefready-api-2hy9.onrender.com/api/ready |
| **Existing Public GitHub Repository** | **LIVE & SYNCED** | https://github.com/codeflix01/BriefReady |

> Anyone (judges, freelancers, customers on separate laptops or mobile phones) can open **https://briefready-flax.vercel.app** directly in any browser without installing software, running a local server, or keeping any laptop powered on.

---

## 2. Actual Deployed Free-Tier Production Stack

| Layer | Actual Deployed Free Service | Configuration & Verified Production Status |
|---|---|---|
| **Frontend (React + TypeScript + Vite)** | **Vercel** (Hobby Free Tier, Global HTTPS CDN) | Auto-deployed from `codeflix01/BriefReady` (`frontend/`), SPA `/invite/:token` rewrites (`frontend/vercel.json`), Deployment Protection disabled (`https://briefready-flax.vercel.app`) |
| **Backend (FastAPI + SQLAlchemy + Alembic)** | **Render** (Web Service Free Tier, Docker) | Singapore (`ap-southeast-1`, `$0/month`, 512 MB RAM, single uvicorn worker `--workers 1`, `MALLOC_ARENA_MAX=2`, co-located with Neon Singapore DB for ~5 ms SQL latency, deploy `dep-dcbu9f6c6qcc73cvrvtg`, commit `a547d55`) |
| **Persistent Cloud Database** | **Neon** (Free Serverless PostgreSQL 18) | Project `briefready-prod` (`AWS Asia Pacific 1 · Singapore`), all 26 tables & Alembic migrations applied (`d4e8a921f7b2 -> e5f9b032c8d3`) |
| **Live Hosted LLM (Text & Structured JSON)** | **GroqCloud (`openai_compatible`)** | `LLM_PROVIDER=openai_compatible`, `LLM_BASE_URL=https://api.groq.com/openai/v1`, **`LLM_MODEL=openai/gpt-oss-120b`** (bounded free-tier fallback: `openai/gpt-oss-120b` → `openai/gpt-oss-20b` → `llama-3.3-70b-versatile`, `reasoning_effort="low"`, JSON prompt guard). **`used_fallback=false`**, **`processing_mode=llm_enhanced`** verified live across all agents |
| **Pretrained Neural NLI (Local Optimized INT8 ONNX)** | **`cross-encoder/nli-deberta-v3-xsmall` (INT8 ONNX)** | Decoupled via `BRIEFREADY_ENABLE_LOCAL_NLI=true` + `BRIEFREADY_NLI_MODEL=deberta` (while keeping heavy local BGE/RapidOCR/Whisper disabled via `BRIEFREADY_DISABLE_NEURAL_MODELS=true`). **`nli_is_neural=true`** verified live with 0 OOM restarts |
| **Hosted Neural Semantic Embeddings** | **Google Gemini (`gemini-embedding-001`, 384d)** | Independently authenticated via `GEMINI_API_KEY` (isolated from Groq `LLM_API_KEY`). **`embedding_is_neural=true`** verified live |
| **Hosted Multimodal (Vision, OCR & Audio)** | **Google Gemini (`gemini-flash-latest`)** | Independently authenticated via `GEMINI_API_KEY` (`ocr_ready=true`, `whisper_audio_ready=true`, `vision_model=gemini/gemini-flash-latest`, SSRF-protected URL extraction `true`) |

---

## 3. Neural NLI Memory Optimization & Accuracy Benchmarks

### A. Comparative ONNX NLI Benchmark (Isolated Subprocess Measurements + Full 79-Test Suite)

| Model & Configuration | Disk Size | Base FastAPI RSS | Peak RSS (Win64) | Avg Inference | 10-Case NLI Suite | Full 79-Test Backend Pytest |
|---|---:|---:|---:|---:|---:|---|
| `Xenova/nli-deberta-v3-xsmall` (Original Default INT8: 2 threads, arena ON) | 83.2 MB | 150.9 MB | 469.8 MB | 13.2 ms | **10 / 10 (100%)** | 79 / 79 |
| **`Xenova/nli-deberta-v3-xsmall` (Production Optimized INT8)** *(selected)* | **83.2 MB** | **150.8 MB** | **399.7 MB (-70.1 MB)** | **64.6 ms** | **10 / 10 (100%)** | **79 / 79 (100%)** |
| `Xenova/nli-deberta-v3-xsmall` (`onnx/model_q4.onnx`) | 219.7 MB | 150.8 MB | 683.4 MB *(OOMs 512MB)* | 32.1 ms | 9 / 10 (90%) | Not selected (OOM) |
| `Xenova/mobilebert-uncased-mnli` (`onnx/model_int8.onnx`) | 25.2 MB | 150.8 MB | 236.0 MB | 15.5 ms | 9 / 10 (90%) | Failed 3 semantic/NLI accuracy tests (AlignAI equivalence & negation blocking) |

**Optimizations Applied for Render 512 MB Stability (`backend/app/ai/models/neural_models.py` & `Dockerfile`):**
- Decoupled `BRIEFREADY_ENABLE_LOCAL_NLI=true` from `BRIEFREADY_DISABLE_NEURAL_MODELS=true` so only the single INT8 NLI model loads locally while embeddings and multimodal processing stay hosted.
- Lazy loading protected by `threading.Lock()`, single-worker inference (`intra_op_num_threads=1`, `inter_op_num_threads=1`, `ORT_SEQUENTIAL`, `uvicorn --workers 1`), concurrency cap (`threading.Semaphore(1)`).
- ONNX Runtime memory controls: `ORT_DISABLE_ALL`, `enable_cpu_mem_arena=False`, `enable_mem_pattern=False`, `session.disable_prepacking="1"`.
- Unpadded single-pair encoding (`tok.no_padding()`), evidence-preserving 192-token sentence windowing, `MALLOC_ARENA_MAX=2`, and Linux `glibc malloc_trim(0)` after inference.

### B. Real Linux 512 MB Render Container Memory Measurements (Live `/api/ready` Telemetry)

| Production Measurement Point | Process RSS (`rss_mb`) | Linux Cgroup (`cgroup_memory_mb`) | OOM Restarts |
|---|---:|---:|---:|
| After cold start & lazy DeBERTa-v3 INT8 load (`briefready-api-2hy9`) | **231.7 MB** | **150.0 MB** | **0** |
| After 3 live multi-category Groq + Neural NLI analyses (`briefready-api-2hy9`) | **471.2 MB** | **466.4 MB** | **0** |
| After complete 27-step live E2E suite incl. DOCX + PNG upload (`briefready-api-2hy9`) | **487.1 MB** | **452.7 MB** | **0** |
| Staging 10-request concurrent stress test (`briefready-api-us`, 2×5 parallel bursts) | **471.7 → 471.9 MB (+0.2 MB plateau)** | **474.8 → 474.9 MB (+0.1 MB plateau)** | **0** |

---

## 4. Genuine Live Groq LLM (`openai/gpt-oss-120b`) Multi-Category Verification

Executed directly against `https://briefready-api-2hy9.onrender.com/api/analyse`:

| Project Category Test | Provider & Model | `used_fallback` | `processing_mode` | Stage Modes | Tokens (Prompt / Completion) | Latency | Key Accuracy Checks |
|---|---|---|---|---|---|---:|---|
| **Website Development** (`"Build a modern website quickly."`) | `groq` / `openai/gpt-oss-120b` | **`false`** | `llm_enhanced` | `extraction: live_groq`, `clarification: live_groq`, `critic: live_groq_critic`, `nli: neural:deberta-v3-xsmall`, `embedding: neural:gemini-embedding-001` | 1,872 / 1,192 | 7,305 ms *(4,126 ms warm UI)* | `confirmed: 0`, `unclear: 1`, `missing: 4`, `questions: 4` (0 hallucinated deliverables) |
| **YouTube Video Editing** (4 weekly 10-min videos, colour grading, subtitles, 2 revisions, undecided Instagram Reels) | `groq` / `openai/gpt-oss-120b` | **`false`** | `llm_enhanced` | All 5 stages live/neural | 2,121 / 1,794 | 17,775 ms | `confirmed: 5`, `unclear: 2`, `questions: 7`, **`reels_questions_count: 1`** (no duplicate Reels questions; confirmed revisions respected) |
| **Logo Design** (organic coffee roastery SVG + social icon, exclude 3D animated intro) | `groq` / `openai/gpt-oss-120b` | **`false`** | `llm_enhanced` | All 5 stages live/neural | 1,989 / 1,357 | 12,019 ms | `confirmed: 4`, `unclear: 1`, `questions: 5`, explicit exclusion preserved |

---

## 5. Actual 27-Step Live Incognito & Two-Browser E2E Regression Results

Executed in real headless Google Chrome via `scripts/verify_public_deployment.py` against `https://briefready-flax.vercel.app` and `https://briefready-api-2hy9.onrender.com` (machine-readable proof in `docs/evaluation/public_deployment_verification.json`):

| Verification Check | Result | Live Evidence |
|---|---|---|
| **Backend `/api/health` & `/api/ready`** | **PASS** | `status: ok`, `version: 6.0.0`, `environment: production`, `database: connected`, `public_frontend_configured: true` |
| **Genuine Live LLM (`live_llm_active`)** | **PASS** | `active_provider: groq (openai_compatible)`, `active_model: openai/gpt-oss-120b`, `fallback_mode: false`, `used_fallback: false` |
| **Genuine Neural Embeddings (`neural_embeddings_active`)** | **PASS** | `gemini/gemini-embedding-001 (hosted neural, 384d)`, `embedding_is_neural: true` |
| **Genuine Neural NLI (`neural_nli_active`)** | **PASS** | `cross-encoder/nli-deberta-v3-xsmall (INT8 ONNX)`, `nli_is_neural: true` |
| **Multimodal OCR & Audio Readiness** | **PASS** | `ocr_ready: true`, `whisper_ready: true`, SSRF-protected URL extraction `true` |
| **Zero `localhost` Requests & Zero Page Errors** | **PASS** | `localhost_requests: []`, `page_errors: []`, `Access-Control-Allow-Origin: https://briefready-flax.vercel.app` |
| **Guest Instant Analysis (3 Categories)** | **PASS** | `"Build a modern website quickly."`, YouTube video editing, and Logo design all passed with live Groq + DeBERTa NLI |
| **Mobile Responsiveness (`390×844`)** | **PASS** | `0 px` horizontal overflow on landing page and mobile customer invitation page |
| **Public HTTPS Customer Invitation Links** | **PASS** | Generated URL uses `https://briefready-flax.vercel.app/invite/<token>` (never `localhost`); opens on mobile (`390×844`); connects customer to exact same `project_id` (`fcf51898-fae0-4255-aca3-9d97eeb98153`, zero duplicate projects); single-use replay blocked |
| **Multimodal Supporting Uploads (DOCX + PNG Screenshot)** | **PASS** | Customer uploaded `.docx` and `.png` screenshot; synced live to Freelancer dashboard with 0 OOM restarts |
| **ClarityEngine Quick Answers & Live Sync** | **PASS** | Customer clarification saved in Neon Postgres, reanalysed via live Groq, and synced to Freelancer dashboard |
| **AlignAI Expectation Twin & Disagreement Detection** | **PASS** | Independent Freelancer & Customer perspectives submitted privately; Alignment Score calculated and synced to both dashboards |
| **Freelancer & Customer Mutual Brief Approval** | **PASS** | Optimistic version-hash lock enforced (HTTP 409 prevented stale-hash approval); both dashboards synced to `"Mutually approved — ready for execution."` on identical immutable hash |
| **BriefSync Execution Plan, Progress & Notes Sync** | **PASS** | Live Groq AI execution plan generated; task completion updated Customer Portal live progress % automatically; Freelancer progress note synced live |
| **Shared Feedback, Scope Change Request & BriefAI Assistant** | **PASS** | Customer feedback and scope change request synced to Freelancer Collaboration tab; live Groq BriefAI answered grounded project questions |
| **Neon Database Reload Persistence** | **PASS** | Full reload on both independent browser sessions preserved project, brief, mutual approval, uploads, tasks, and notes |
| **Production Security (Zero Dev OTP Exposure)** | **PASS** | `email_otp_delivery.mode: smtp_not_configured` (zero `dev_code`/`otp_code` ever returned); all secrets stored exclusively in Render encrypted environment variables |

---

## 6. Actual Live Public Deployment Screenshots

- **Guest Standalone Analysis (`"Build a modern website quickly."` — all 5 live Groq + Neural NLI + Neural Embedding stage badges GREEN, zero fallback banner):** `docs/screenshots/public_01_guest_challenge_example.png`
- **Freelancer Mutual Approval Synchronised (`Mutually approved — ready for execution.`):** `docs/screenshots/public_02_mutual_approval_synced.png`
- **Customer Portal Live BriefSync Progress, AlignAI & Progress Notes:** `docs/screenshots/public_03_briefsync_customer_portal.png`

---

## 7. Remaining Honest Production Limitations (Free Tier)

1. **Render Free-Tier Cold Start & 512 MB Headroom:** Render's `$0/month` Web Service spins down after 15 minutes of inactivity (~30–50 s cold wake-up). With `cross-encoder/nli-deberta-v3-xsmall` INT8 active, Linux cgroup memory stabilizes at ~453–475 MB / 512 MB (zero OOM restarts observed across 10 concurrent requests and the full 27-step suite, though unusually large multi-megabyte scanned PDFs should be kept within the 10 MB upload limit).
2. **Groq Free-Tier Rate Limits:** Groq's free tier enforces per-minute RPM/TPM quotas on `openai/gpt-oss-120b`. BriefReady implements bounded fallback across `openai/gpt-oss-120b` → `openai/gpt-oss-20b` → `llama-3.3-70b-versatile` (never rotating indefinitely) and transparently discloses fallback mode if all free-tier quotas are simultaneously exhausted.
3. **Gemini Regional Behavior on Multimodal Vision/Audio from Singapore:** Hosted Gemini neural embeddings (`gemini-embedding-001`) operate cleanly; however, Google AI Studio's free-tier `generateContent` endpoint may occasionally apply regional restrictions (`HTTP 400`) to Singapore datacenter egress IPs for optional Gemini Vision/Audio calls while text/DOCX/PDF extraction and Groq LLM generation continue unaffected.
4. **Optional Outbound Email OTP:** Outbound SMTP is optional and unconfigured (`smtp_not_configured`); invitation security relies on cryptographic single-use HMAC-SHA256 tokens, recipient email binding, password verification, expiry, and revocation. No development OTP codes are ever exposed.
5. **Round 3 Reserved Features:** **BriefDNA**, **Scope Simulator**, and **DoneProof** remain strictly reserved for Round 3; voice/video calling is intentionally omitted.
