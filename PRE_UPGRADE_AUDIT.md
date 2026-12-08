# BriefReady — Pre-Upgrade Source Audit Report (V1 → V2)

**Audit Date:** 2026-12-07  
**Audited Branch / Baseline Commit:** `master` (`6aec78f`) → branched to `v2-upgrade` before any edits  
**Baseline Test Results (Verified Live Before Upgrade):**
- Backend Pytest: **14 / 14 passed** (`5.58s`)
- Frontend Vitest: **3 / 3 passed**

---

## 1. Existing Architecture Inventory (Preserved in V2)
- **Backend (`backend/app/`):** FastAPI app with 6 modular routers (`auth_router.py`, `analyse_router.py`, `projects_router.py`, `invitations_router.py`, `briefs_router.py`, `execution_router.py`), 22 normalized SQLAlchemy 2.0 tables (`models/entities.py`), Alembic initial migration (`182bdbfbc4de_initial_schema.py`), Argon2id + revocable DB sessions (`security/auth.py`), and bounded state-graph orchestrator (`ai/orchestrator.py`).
- **Frontend (`frontend/src/`):** React 19 + TypeScript + Vite 6 + Tailwind CSS 4 + React Router 7 + TanStack Query + Recharts + Framer Motion across 6 pages (`LandingReviewPage`, `AuthPage`, `DashboardPage`, `ProjectWorkspacePage`, `InviteAcceptPage`, `CustomerPortalPage`) and 5 reusable components (`EvidenceCanvas`, `BriefEditor`, `ReadinessPanel`, `Navbar`, `StatusBadge`).
- **Knowledge Base & Evaluation:** 11 category JSON files in `knowledge_base/`, 105-case dataset in `datasets/`, evaluation script `scripts/evaluate_ai.py`, and two-browser Playwright harness `scripts/e2e_two_browser_test.py`.

---

## 2. Verification of the 10 Identified Technical Weaknesses

Every weakness was independently verified directly against the V1 source code:

| # | Weakness Investigated | Verified in V1 Code? | Exact Location & Root Cause | V2 Upgrade Plan |
| --- | --- | --- | --- | --- |
| 1 | Semantic embeddings used feature hashing rather than a pretrained neural model | **Confirmed** | `backend/app/ai/retrieval/rag_engine.py:24` (`compute_semantic_embedding` used `hashlib.blake2b` 128-dim signed hashing) | Replace primary embedder with real pretrained 384-dim `BAAI/bge-small-en-v1.5` (ONNX via `onnxruntime` + `tokenizers`), batching, LRU caching, model metadata, and clearly labeled fallback only if unavailable. |
| 2 | Evidence entailment used lexical overlap + regex negation rather than a trained NLI model | **Confirmed** | `backend/app/ai/agents/evidencetrace_agent.py:121-180` (token overlap ratio + negation regex only) | Integrate genuine pretrained neural NLI model (`cross-encoder/nli-deberta-v3-xsmall` via ONNX Runtime) producing calibrated `entailment` / `contradiction` / `neutral` probabilities as Stage 4 alongside Stages 1–3 & 5–6. |
| 3 | Project-specific RAG memory retrieved but not passed into extraction/clarification/planning prompts | **Confirmed** | `backend/app/ai/orchestrator.py:163-190` retrieved `ctx.project_context` into summary metadata but passed only `ctx.domain_context` to `extract_requirements()` | Inject authorized `project_context` (with context budget, deduplication, and prompt-injection fencing) directly into Extraction, Clarification, Planning, and BriefAI Assistant prompts. |
| 4 | Invitation email verification checked email match without verifying actual email ownership | **Confirmed** | `backend/app/routers/invitations_router.py:173-179` validated `inv.recipient_email == payload.email` without an OTP/magic-link ownership challenge | Add genuine 6-digit cryptographically hashed Email OTP ownership challenge (`POST /api/invitations/{token}/request-otp`) with expiry, rate limiting, and optional SMTP/Resend delivery; explicitly label unverified local mode when SMTP is unconfigured. |
| 5 | OCR and multimodal document understanding were incomplete | **Confirmed** | `backend/app/ai/agents/document_agent.py:124-137` returned placeholder warning without OCR | Integrate real `rapidocr-onnxruntime` (PaddleOCR v4 ONNX) extracting actual text, bounding boxes, page numbers, and confidence scores from PNG/JPG screenshots and scanned image-only PDF pages. |
| 6 | Adaption AI integration not configured | **Confirmed** | `backend/app/config.py:45-46` had blank placeholders; no client code existed | Inspect official Adaption AI docs (`https://api.prod.adaptionlabs.ai`, `/api/v1/datasets`, `Bearer ptlive_*`), implement real documented client (`backend/app/ai/adaption_client.py` + `scripts/adaption_sync.py`), and transparently report missing `ADAPTION_AI_API_KEY` blocker without faking remote calls. |
| 7 | Public deployment remained unverified | **Confirmed** | No cloud deployment credentials (`RENDER`/`VERCEL`/`GH_TOKEN`) exist in local environment | Harden Dockerfiles, `vercel.json`, `render.yaml`, PostgreSQL+pgvector SQL path, and `DEPLOYMENT_GUIDE.md`; clearly state live URL remains pending Team Pookie hosting login. |
| 8 | V1 evaluation measured only deterministic pipeline (`allow_llm=False`) | **Confirmed** | `scripts/evaluate_ai.py:44` ran `allow_llm=False` only, without comparing live LLM-only vs V1 deterministic vs V2 Neural Hybrid | Expand dataset to 320 reviewed cases (80 dev + 240 held-out) and run genuine comparative benchmark across System A (Live Ollama LLM-only), System B (V1 Deterministic), and System C (V2 Neural Embeddings + BM25/RRF + Neural NLI + EvidenceTrace). |
| 9 | Database vector retrieval ran in Python memory without PostgreSQL pgvector SQL path or 384-dim schema metadata | **Confirmed** | `backend/app/models/entities.py:390-401` stored `embedding_json` only; `rag_engine.py` scored in Python | Add `embedding_model` and `embedding_dim` columns + Alembic migration, support PostgreSQL `pgvector` native `<=>` cosine distance SQL path when on PostgreSQL, and maintain compatible SQLite local fallback. |
| 10 | Local SQLite `-wal`/`-shm` files untracked in repo root | **Confirmed** | `git status -s` showed `briefready_dev.db-wal` and `briefready_dev.db-shm` | Update `.gitignore` and `package_delivery.py` to strictly exclude `*.db*`, `*-wal`, `*-shm`, `.env*`, caches, and build artefacts. |

---

## 3. UI/UX Audit Summary (V1 → V2 Redesign Scope)
- V1 used a conventional indigo/slate SaaS palette.
- V2 will redesign the entire frontend (Landing Page, Instant Review Studio, Freelancer Dashboard, Project Workspace, and Customer Portal) into a distinctive **Editorial Modernism + Playful Geometric** BriefReady identity (`#F8F7F2` warm cream canvas, `#171717` ink, `#4565EF` electric blue, `#FF793E` tangerine orange, `#5AC484` fresh green, `#FFC83D` sunshine yellow, `#C287D8` soft lilac, Space Grotesk + DM Sans typography, custom geometric SVG compositions) while preserving 100% of existing working workflows.
