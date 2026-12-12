# BriefReady (V9)

### Evidence-Backed AI Requirement Intelligence & Project Assurance Platform

**Better requirements. Clearer expectations. Verified delivery.**

---

## Live Public Application

- **Public Website (Vercel):** https://briefready-flax.vercel.app
- **Public Backend API (Render):** https://briefready-api-2hy9.onrender.com
- **System Health:** https://briefready-api-2hy9.onrender.com/api/health
- **AI Readiness:** https://briefready-api-2hy9.onrender.com/api/ready
- **Verification & Security Docs:** [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md) · [FINAL_V9_PRODUCT_QUALITY_REPORT.md](FINAL_V9_PRODUCT_QUALITY_REPORT.md) · [REMOTE_PLAYWRIGHT_WORKER_DEPLOYMENT.md](REMOTE_PLAYWRIGHT_WORKER_DEPLOYMENT.md)

> **Hosted Production Stack:** Vercel (Hobby Tier, with same-origin `/api/*` rewrite proxy for first-party `HttpOnly` auth cookies) · Render Free Docker Web Service (512 MB cap, Singapore) · Neon PostgreSQL 18 (Singapore) · Live Groq LLM (`openai/gpt-oss-120b`, `used_fallback=false`) · Hosted Neural Embeddings (`gemini/gemini-embedding-001`, 384d) · Pretrained Neural NLI (`cross-encoder/nli-deberta-v3-xsmall` INT8 ONNX). Render free services sleep after 15 minutes of inactivity (~30–50s cold wake).

---

## Problem Statement & Product Scope

Freelancers and small teams routinely receive informal, incomplete customer requests across chats, emails, screenshots, voice notes, and PDFs. Missing decisions, ambiguous wording, and mismatched expectations cause costly rework and scope disputes.

BriefReady preserves the original standalone request-to-brief workflow (requiring **no registration or external integrations**) while extending into a complete collaborative project lifecycle:

`Ambiguous Request → Multimodal Extraction → EvidenceTrace → ClarityEngine → AlignAI (Expectation Twin + Scope Mediator) → BriefDNA (GraphRAG) → Scope Simulator (CPM + Decimal) → Mutual Approval → BriefSync Execution → DoneProof Verification → Final Human Acceptance`

---

## Core Capabilities

### 1. Standalone + Collaborative Project Intelligence
- **EvidenceTrace:** Preserves original wording verbatim; classifies confirmed requirements, unclear wording, missing decisions, tentative items, explicit exclusions, and semantic contradictions using exact substring quotation matching + Neural NLI entailment/contradiction verification.
- **ClarityEngine:** Dynamically generates prioritized (`Critical`, `High`, `Medium`, `Low`), domain-appropriate clarification questions with priority reasoning, affected deliverables, duplicate suppression, and `Not sure` / `Decide later` deferral safety.
- **AlignAI (Expectation Twin + AI Scope Mediator):** Collects independent private customer and freelancer perspectives (withheld from the counterpart until both submit), detects alignments/contradictions/missing expectations, and runs neutral evidence-backed mediation.
- **BriefSync & BriefAI:** Version-controlled editable project briefs with immutable hash-bound mutual approval, AI execution planning, milestone/task progress tracking, feedback, scope change requests, and context-aware RAG assistance (`BriefAI`).
- **Multimodal Source Ingestion:** Text, WhatsApp/email screenshots, PNG/JPG/WEBP images, PDF, DOCX, TXT/MD, audio notes, and SSRF-pinned website URL extraction.

### 2. Three Major Round 3 Innovations (V9 Completed)

#### A. BriefDNA — Living Project Knowledge Graph & Entity-Linked GraphRAG
- Persists typed entities (`requirement`, `source`, `assumption`, `decision`, `task`, `exclusion`, `conflict`, `brief_version`, `evidence`, `expectation`) and weighted typed edges (`SUPPORTED_BY`, `CONTRADICTS`, `RESOLVED_BY`, `IMPLEMENTED_BY`, `EXCLUDES`, `DEPENDS_ON`, etc.) in `graph_nodes`, `graph_edges`, and `cross_document_conflicts`.
- Enforces role/visibility filtering (`shared` vs `freelancer_only`) **before** scoring and graph traversal.
- Traverses focused seed nodes (`<= 2` top entity/vector hits), applies intent-weighted 1–2 hop expansion (`preferred_edges`), scores relevance with capped `score_floor` filtering, and detects cross-document numerical/polarity contradictions via Neural NLI.

#### B. Scope Simulator — Isolated What-If CPM & Strict Decimal Cost Engine
- Prefers the mutually approved brief baseline (`baseline_mode="approved_scope"`), tracks canonical 64-char `baseline_fingerprint`, `scenario_revision`, and `scenario_content_hash`, and rejects stale scenario approvals (`HTTP 409`).
- Separates freelancer internal budget/rate modeling from `proposed_customer_price` exposure cleanly.
- Computes deterministic Critical Path Method (`compute_cpm_schedule`: topological Kahn ordering, cycle detection, forward/backward pass, float, critical path) and exact `Decimal` cost math guarded by `parse_decimal_strict()` (rejecting `NaN`, `Infinity`, scientific notation, malformed decimals, ambiguous commas, and negatives with `HTTP 400`).

#### C. DoneProof — Evidence-Backed Delivery Verification & Mutual Acceptance
- Generates verifiable `AcceptanceCriterion` checklists anchored strictly to the **mutually approved** brief version and `content_hash`.
- Supports multi-tier delivery verification:
  - Isolated Playwright Chromium worker (`browser-worker/app.py`: desktop `1280x800`, tablet `768x1024`, mobile `390x844` overflow checks, non-destructive form validation inspection, soft-404 & excluded DOM/payment signature checks, internal link checks, real JPEG screenshots)
  - Backend pre-connection SSRF-pinned HTTP-DOM fallback when remote Chromium is unavailable (explicitly marking interactive checks `verification_unavailable`, never fabricating a pass)
  - Document/image evidence + Neural NLI entailment/contradiction verification.
- Enforces mutual-acceptance integrity: freelancers are blocked (`HTTP 403`) from self-approving criterion human reviews; mutual waivers require a project-owned, completed, non-stale `verification_run_id`, active brief hash match, and two distinct-role signers (`customer` + `freelancer`).

---

## Technology Stack & AI Architecture

| Layer | Implementation |
|---|---|
| Frontend | React 18, TypeScript, Vite 6, Tailwind CSS |
| Backend | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Live LLM (Cloud) | Groq OpenAI-compatible API (`openai/gpt-oss-120b`, bounded fallback, `used_fallback=false`) |
| Local Dev LLM (Optional) | Ollama (`gemma3:4b`) |
| Neural Embeddings | Hosted Gemini `gemini-embedding-001` (production, 384d) / Local `BAAI/bge-small-en-v1.5` INT8 ONNX (benchmarks) |
| Neural NLI | `cross-encoder/nli-deberta-v3-xsmall` INT8 ONNX |
| Retrieval | Hybrid RAG (`BM25` + Semantic + RRF) + BriefDNA Entity-Linked GraphRAG |
| OCR / Audio / Docs | RapidOCR / Tesseract, PyMuPDF, python-docx, Gemini multimodal / Whisper fallback |
| Database | Neon PostgreSQL 18 (production) · SQLite (isolated local tests) |
| Auth & Crypto | HS256 JWT + rotation (`JWT_PREVIOUS_SECRETS`), Argon2id (`argon2-cffi`), `UserSession` DB revocation, `HttpOnly` cookie + in-memory tab token |
| Remote Browser Worker | Standalone FastAPI + Playwright Chromium (`browser-worker/app.py`) |

---

## Verified Test & Benchmark Results (Local V9 Candidate Baseline)

- **Backend Automated Tests (`pytest`):** **`112 / 112 PASSED`** (`120.98s`, clean SQLite DB; includes core workflows, V8 adversarial checks, V9 release checks, 35-point security regression tests, `test_v9_final_corrections.py`, and `test_brief_deadline_and_fields.py`).
- **Frontend Verification:** `tsc --noEmit` (`0` errors), Vitest **`7 / 7 PASSED`**, `vite build` (`0` `.map` files in `dist/`).
- **BriefDNA 40-Query Exact-Entity Benchmark (`BAAI/bge-small-en-v1.5` local ONNX — distinct from hosted Gemini embeddings in production):**
  - Exact Node Precision: **`0.4062`** | Exact Node Recall: **`0.8625`** | Exact Node F1: **`0.5470`**
  - Precision@5: **`0.4062`** | Recall@5: **`0.8625`** | Evidence-Path Correctness: **`0.800`** | Distractor Rejection Rate: **`1.000`**
- **Scope Simulator Deterministic CPM & Decimal Benchmark:** **`50 / 50` (`100.0%`) PASSED**, `0.047 ms` avg latency.
- **DoneProof 20-Case Adversarial Matrix (local Playwright Chromium + INT8 DeBERTa NLI):** **`19 / 20` (`95.0%`)**, **`0` false positives**, **`0` false negatives**.

---

## Security Architecture Summary

See [SECURITY_AUDIT_REPORT.md](SECURITY_AUDIT_REPORT.md) for all 35 evaluated controls:
- **Zero Persistent Web Storage JWTs:** `localStorage` and `sessionStorage` do not store authentication tokens; auth uses server-issued `HttpOnly` cookies (proxied same-origin via Vercel `/api/*` rewrite) and an ephemeral per-tab memory variable.
- **Pre-Connection SSRF & DNS-Rebinding Pinning:** `PinnedPublicSyncBackend` / `PinnedPublicAsyncBackend` (`httpcore.connect_tcp` override) pins resolved public IPs prior to TCP dial, blocking loopback, link-local, metadata (`169.254.169.254`), private CIDRs, octal/hex/decimal IPv4, IPv6-mapped IPv4, and credentialed URLs; `browser-worker/app.py` also blocks Service Workers (`service_workers="block"`) and proxies external subresources/redirects through pre-pinned sockets.
- **RBAC, CSRF & Tenant Isolation:** Dual `IP + User` rate limiting on expensive AI routes, `Origin`/`Referer` CSRF guard on cookie-only mutations, project-membership + role authorization checks on every endpoint, Argon2id hashing, DOCX ZIP-bomb/zip-slip & file magic-byte validation, and secret log scrubbing (`redact_secrets`).
- **Dependency Audit:** `npm audit --omit=dev` reported `0` production advisories (`3` dev-only `vitest`/`@vitest/mocker`/`tinypool` advisories). `pip-audit`, `bandit`, `semgrep`, and `safety` were not installed in the workspace environment.

---

## Local Setup

```powershell
git clone https://github.com/codeflix01/BriefReady.git
cd BriefReady

# Backend
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .\.env.example .\.env   # configure SECRET_KEY & LLM/GEMINI keys
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

In a second terminal:
```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

---

## Local vs. Production Capabilities & Known Limitations

- **Interactive Remote Browser Execution (`DoneProof`):** Works locally via Playwright Chromium (`19/20` adversarial benchmark). On Render Free (`512 MB` RAM limit), launching Chromium inside either the API container (`668.7 MB` combined) or standalone `browser-worker` (`633.6 MB` measured peak RSS) exceeds `512 MB`. Therefore, hosted production requires an isolated `>= 1 GB` Docker worker host (`DONEPROOF_BROWSER_WORKER_URL` + `DONEPROOF_BROWSER_WORKER_TOKEN`); without it, production uses HTTP-DOM fallback and explicitly marks interactive DOM checks `verification_unavailable`.
- **PostgreSQL Native RLS:** Application-level ORM tenant isolation (`require_project_membership`) enforces cross-project isolation on all API routes, and `backend/scripts/postgres_rls_setup.sql` + `set_pg_tenant_context()` prepare non-owner (`NOBYPASSRLS`) native Postgres policies. Production Neon still connects as table owner (`neondb_owner`) until staging verification of the non-owner role is completed.
- **Provider Quotas & Regional Limits:** Free-tier Groq/Gemini rate limits and cold starts on Render Free can affect latency. Deterministic fallbacks are never disguised as live LLM outputs (`used_fallback` is always disclosed).

---

## Team & AI Tool Disclosure

| Team Member | Responsibility |
|---|---|
| Prasheeta Bang | Backend Development, Testing, Security & Integration |
| Shreyas Warghude | AI Integration & Evaluation |
| Pravarchu Thool | Frontend & UI Integration |

BriefReady uses open-source libraries, pretrained neural models (`cross-encoder/nli-deberta-v3-xsmall`, `BAAI/bge-small-en-v1.5`), hosted model APIs (`openai/gpt-oss-120b` via Groq, `gemini-embedding-001` via Gemini), and AI-assisted development tooling.

---

**BriefReady V9 — Agree on what needs to be built, simulate the impact, and verify the delivery.**
