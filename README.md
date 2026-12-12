# BriefReady

### Evidence-Backed AI Project Requirement Intelligence

**Better requirements. Clearer expectations. Better projects.**

## Live Public Deployment (Round 2)

- **Public Website:** https://briefready-flax.vercel.app
- **Public Backend API:** https://briefready-api-2hy9.onrender.com
- **Health Endpoint:** https://briefready-api-2hy9.onrender.com/api/health
- **AI Readiness Endpoint:** https://briefready-api-2hy9.onrender.com/api/ready
- **Deployment & Verification Report:** [FINAL_PUBLIC_DEPLOYMENT_REPORT.md](FINAL_PUBLIC_DEPLOYMENT_REPORT.md)

> **Live Production Stack:** Vercel (Hobby Free Tier) · Render Docker Free Tier (Singapore) · Neon PostgreSQL 18 (Singapore) · Live Groq LLM (`openai/gpt-oss-120b`, `used_fallback=false`) · Optimized Pretrained Neural NLI (`cross-encoder/nli-deberta-v3-xsmall` INT8 ONNX, `nli_is_neural=true`) · Hosted Neural Embeddings (`gemini/gemini-embedding-001`, 384d, `embedding_is_neural=true`). If the free Render backend has been idle for >15 minutes, the first request may take ~30–50 seconds to wake up.

## Overview

BriefReady is an AI-powered requirement intelligence and collaborative project management platform designed for freelancers, customers and small teams.

It transforms informal, incomplete customer requests into structured, editable and evidence-backed project briefs while helping both parties establish a shared understanding before execution begins.

## Problem Statement

Freelancers frequently receive vague project requirements through messages and emails. Missing deadlines, unclear deliverables, undefined budgets and conflicting expectations can result in unnecessary revisions, scope creep and project delays.

BriefReady addresses this problem by separating confirmed requirements from ambiguity and missing decisions without presenting assumptions as facts.

## Core Features

### EvidenceTrace — Evidence-Backed Requirement Intelligence

- Confirmed, unclear and missing requirement classification.
- Exact source quotations and evidence verification.
- Tentative requirement and explicit exclusion detection.
- Semantic contradiction detection.
- Editable requirement classifications.
- Confirmed-only deliverables checklist.

### ClarityEngine — Adaptive Requirement Clarification

- Dynamically generated project-specific questions.
- Critical, High, Medium and Low priority classification.
- Priority explanations and affected deliverables.
- Answered and unanswered question tracking.
- Dynamic requirement readiness calculation.

### AlignAI — Expectation Alignment Intelligence

**Expectation Twin**

- Independent customer and freelancer perspectives.
- Private expectation drafts.
- Semantic expectation comparison.
- Alignment scoring and mismatch detection.

**AI Scope Mediator**

- Evidence-backed disagreement analysis.
- Neutral resolution suggestions.
- Mutual decision approval.

### BriefSync — Collaborative Project Workspace

- Secure project-specific customer invitations.
- Connected freelancer and customer dashboards.
- Editable and version-controlled project briefs.
- Mutual brief approval.
- AI-assisted execution planning.
- Task and milestone management.
- Shared progress tracking.
- Customer feedback and scope change requests.
- Automatic project synchronisation.

### Multimodal Requirement Intelligence

- Text and additional customer messages.
- Images and screenshots.
- PDF and Word documents.
- Audio recordings.
- Website reference links.
- Source-specific evidence attribution.

### BriefAI — Project-Aware Assistant

- Context-aware project assistance.
- Retrieval-augmented generation.
- Project-specific memory.
- Requirement and progress-related assistance.

## Technology Stack

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, FastAPI, Pydantic |
| AI | Agentic AI, LLM, NLP, Neural NLI |
| Local LLM | Ollama, Gemma 3 4B |
| Semantic Intelligence | BGE Embeddings, DeBERTa NLI |
| Retrieval | Hybrid RAG, BM25, Reciprocal Rank Fusion |
| Document Intelligence | RapidOCR, document extraction, Whisper-based transcription |
| Database | SQLite, PostgreSQL, SQLAlchemy, Alembic |
| Authentication | JWT, Argon2 |
| Testing | Pytest, Vitest, Playwright |
| Deployment | Docker, Vercel and Render configurations |

## System Architecture

Customer Request and Supporting Materials

↓  

Multimodal Source Processing

↓  

AI Requirement Extraction

↓  

EvidenceTrace Verification

↓  

ClarityEngine Clarification

↓  

AlignAI Expectation Comparison

↓  

Editable Project Brief and Mutual Approval

↓  

BriefSync Execution and Collaboration

## Run Locally

### Prerequisites

- Python 3.12
- Node.js and npm
- Ollama for local LLM inference
- Git

### Clone Repository

```bash
git clone https://github.com/codeflix01/BriefReady.git
cd BriefReady
```

### Environment Configuration

Copy `.env.example` to `.env` and configure the supported AI provider.

For local inference, use Ollama with Gemma 3 4B.

### Backend

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend

Open a separate terminal from the project root.

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

### Local Application

- Frontend: http://localhost:5173
- Backend: http://127.0.0.1:8000
- API Documentation: http://127.0.0.1:8000/docs

### Reproducible Tests & Quantitative Benchmarks

```powershell
# Backend migration + full test suite
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m pytest tests -v

# Reproducible Round 3 module benchmark (GraphRAG, Scope Simulator CPM, DoneProof)
.\.venv\Scripts\python.exe scripts/evaluate_round3_benchmarks.py

# Frontend tests, TypeScript check & production bundle
cd ..\frontend
npm.cmd test
npm.cmd run build
```

Observed local verification results (isolated SQLite, `alembic` head `a8c4e190b3d2`):

- **Backend Automated Suite:** `109 passed, 0 failed` (`72.38s`).
- **Frontend Automated Suite:** `9 passed, 0 failed` (`LandingReview.test.tsx` + `Round3Modules.test.tsx`) + clean `tsc --noEmit && vite build` (`sourcemap: false`).
- **BriefDNA GraphRAG Benchmark (40 queries):** `Recall@5 = 1.0`, `Precision@5 = 0.6396`, `F1@5 = 0.7802`, `0` cross-project or private-task leaks, `34.57 ms` average latency.
- **Scope Simulator CPM Benchmark (50 cases):** `50/50 (100.0%)` across DAG schedules, cycle detection (`400`), and strict `Decimal` validation.
- **DoneProof Verification Benchmark (20 cases):** `20/20 (100.0%)`, `0` fabricated passes (`verification_unavailable` reported honestly when remote Playwright browser verification is absent).

Evaluation reports ([ROUND3_FINAL_EVALUATION_REPORT.md](ROUND3_FINAL_EVALUATION_REPORT.md), [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md)) and remote Playwright worker deployment config & guide ([REMOTE_PLAYWRIGHT_WORKER_DEPLOYMENT.md](REMOTE_PLAYWRIGHT_WORKER_DEPLOYMENT.md), [browser-worker/render.yaml](browser-worker/render.yaml)) are included in the repository.

## Responsible AI and Security

- Evidence-backed requirement verification (`EvidenceTrace`) and Neural NLI (`cross-encoder/nli-deberta-v3-xsmall` INT8 ONNX).
- Cookie-backed authentication (`HttpOnly` session cookies + ephemeral in-memory tab token; zero `localStorage`/`sessionStorage` JWT persistence).
- Pre-connection SSRF DNS pinning (`PinnedPublicAsyncBackend` blocking loopback, RFC1918, CGNAT, metadata, octal/hex/decimal IP obfuscations).
- Magic-byte file upload verification and DOCX zip-slip / zip-bomb caps (`50 MB`).
- Role-based access control (`403` preventing freelancer self-approval on DoneProof acceptance criteria) and mutually signed waiver governance.
- PostgreSQL non-owner RLS staging script (`backend/scripts/postgres_rls_setup.sql`).

## Known Limitations

- Interactive JavaScript UI verification (`verification_mode="playwright_url"`) requires deploying the optional isolated `browser-worker/` container and configuring `BROWSER_WORKER_URL`; without it, DoneProof marks interactive checks `verification_unavailable` after SSRF-pinned HTML markup checks rather than claiming browser click verification.
- Offline sandbox dependency vulnerability audits (`npm audit`) require network access to `registry.npmjs.org` and remain unverified offline.
- AI extraction quality depends on source clarity and configured hosted inference provider availability.

## Round 3 Completed Modules

### 1. BriefDNA (`backend/app/ai/agents/briefdna_engine.py`, `backend/app/routers/briefdna_router.py`)
Living project knowledge graph persisting `GraphNode`, `GraphEdge`, and `CrossDocumentConflict` records, entity-linked GraphRAG retrieval scoped strictly by `project_id` and `viewer_role`, and NLI-backed cross-source contradiction detection.

### 2. Scope Simulator (`backend/app/ai/agents/scope_simulator_engine.py`, `backend/app/routers/simulator_router.py`)
Isolated What-If Critical Path Method (`compute_cpm_schedule`) with Kahn topological cycle detection, strict `Decimal` accounting (`parse_decimal_strict`), customer privacy redaction of internal freelancer cost rates, and canonical `baseline_fingerprint` stale invalidation (`409 Conflict`).

### 3. DoneProof (`backend/app/ai/agents/doneproof_engine.py`, `backend/app/routers/doneproof_router.py`, `browser-worker/`)
Mutually approved brief-anchored `AcceptanceCriterion` derivation, SHA-256 `DeliveryEvidence` tracking, SSRF-pinned HTTP-DOM / remote Playwright `VerificationRun` execution, strict customer-only criterion sign-off (`403` freelancer block), run-version-bound mutual waivers, and gated final `ProjectAcceptance`.

### Judge Evaluation Quick Start (1-Click Isolated Demo)
- Click **Launch Interactive Judge Demo** on `/` or `/auth` (`POST /api/demo/judge-workspace`) to provision an isolated per-session seeded demo workspace containing cross-source conflicts, approved brief, DAG tasks, Scope Simulation, DoneProof acceptance criteria, and dual-role customer credentials for multi-tab verification.

## Team Pookie

| Team Member | Responsibility |
|---|---|
| Prasheeta Bang | Backend Development, Testing and Integration |
| Shreyas Wargude | AI Integration |
| Pravarchu Thool | Frontend and UI Integration |

## Hackathon Submission

**CodeAstra India — Round 2 & Round 3**

BriefReady was developed to reduce requirement ambiguity, prevent scope misunderstandings, verify delivery evidence, and improve transparency between freelancers and customers.

## Acknowledgements

The project uses open-source technologies, pretrained AI models and AI-assisted development tools. Supporting disclosures, evaluation reports and third-party notices are included in the repository.

---

**BriefReady — Agree on what needs to be built before the building begins.**
