# BriefReady (V9)

### Evidence-Backed AI Requirement Intelligence & Project Assurance Platform

**Better requirements. Clearer expectations. Verified delivery.**

---

## Live Public Application

- **Public Website (Vercel):** https://briefready-flax.vercel.app
- **Public Backend API (Render):** https://briefready-api-2hy9.onrender.com
- **System Health:** https://briefready-api-2hy9.onrender.com/api/health
- **AI Readiness:** https://briefready-flax.vercel.app/api/ready · https://briefready-api-2hy9.onrender.com/api/ready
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

### 3. Authorised V9 Final Release Corrections (On Original `434f6e2` Parity Baseline)
- **Customer Create Project Restriction:** Hides project-creation navigation and buttons from `customer` accounts in `DashboardPage.tsx` and enforces `HTTP 403` on `POST /api/projects`.
- **Shared Invitation Passcode:** Freelancers can set an optional shared passcode when issuing customer invitation links (`passcode_hash` + `passcode_attempts`, 5-attempt `HTTP 429` lockout, `HTTP 401` on missing/invalid passcode in `InviteAcceptPage.tsx` and `invitations_router.py`).
- **Clickable ClarityEngine Suggested Answers:** Converts freelancer suggested option chips in `ProjectWorkspacePage.tsx` into interactive `<button>` controls synchronized with `api.analyseProject` readiness and brief recalculation.
- **Readable Draft Brief Formatting:** Adds numbered Markdown headings (`## 1.`–`## 8.`), a `Scope Status` blockquote, stripped extractor prefixes (`Target timeline:`, `Stated budget:`, `Responsibility:`, `Acceptance criterion:`, `Revisions included:`), and trimmed trailing punctuation in `brief_agent.py` without altering `BriefEditor.tsx`.

### 4. Non-Destructive Database Migration Compatibility
- Preserves Neon PostgreSQL `briefready-prod` existing V9 tables (`graph_nodes`, `graph_edges`, `cross_document_conflicts`, `scope_simulations`, `simulation_task_overrides`, `acceptance_criteria`, `delivery_evidences`, `verification_runs`, `verification_results`, `acceptance_waivers`, `project_acceptances`) and all existing user/project records without schema resets or table drops.
- Chains `h8c2e365f1a6 -> i9d3f476a2b7 -> j0e4a587b3c8_v9_restore_compatibility.py` idempotently to ensure `invitations.passcode_hash` and `invitations.passcode_attempts` exist cleanly while preserving `v9-production-backup` (`434f6e2`) and Neon child branch `v9-prod-backup`.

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

## Verified Test & Benchmark Results (Restored V9 Baseline + 4 Fixes)

- **Backend Automated Tests (`pytest`):**
  - Complete Backend Suite (V9 Baseline + [test_v9_four_authorised_fixes.py](backend/tests/test_v9_four_authorised_fixes.py)): **`115 / 115 PASSED`** (`231.98s`, isolated SQLite DB through `j0e4a587b3c8`, including core workflows, V8 adversarial checks, V9 release checks, 35-point security regression tests, `test_v9_final_corrections.py`, `test_brief_deadline_and_fields.py`, customer `403` create-project block, invitation passcode `401`/`200`, draft brief formatting cleanup, and isolated dual-role judge demo workspaces).
- **Frontend Verification:** `tsc --noEmit` (`0` errors), Vitest **`10 / 10 PASSED`** (`Round3Modules.test.tsx` `7` + `LandingReview.test.tsx` `3`), `vite build` (`0` `.map` files in `dist/`).
- **Live Public Endpoint Verification (`https://briefready-flax.vercel.app`):** Verified `/api/health` (`version: 9.0.0`), `/api/ready` (`groq` `openai/gpt-oss-120b` `fallback_mode: false`, Gemini `384d` embeddings `embedding_is_neural: true`, INT8 DeBERTa NLI `nli_is_neural: true`, `database: connected`), empty input `422`, customer `POST /api/projects` `403`, and live BriefDNA/Scope Simulator/DoneProof/ClarityEngine/passcode flows.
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
- **Dependency Audit:** `pip-audit -r backend/requirements.txt` reported **`0` known vulnerabilities**, `npm audit --omit=dev --audit-level=high` reported **`0` production advisories**, and repository secret scans found **`0` leaked live credentials**.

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
- **Provider Quotas & Regional Limits:** Free-tier Groq/Gemini rate limits and cold starts on Render Free (~30–50s after 15 minutes idle) can affect latency. Deterministic fallbacks are never disguised as live LLM outputs (`used_fallback` is always disclosed).
- **Email OTP & Judge Demo Entry:** Transactional SMTP OTP delivery is unconfigured (`smtp_not_configured`), so multi-party invite security relies on hashed single-use invite links, optional email binding, and shared invitation passcodes. Isolated 1-click **Try Freelancer Demo** and **Try Customer Demo** sessions (with dedicated paired demo credentials for independent cross-browser collaboration) are exposed on `/` and `/auth`; existing private accounts and projects remain isolated behind owner authentication.

---

## Product Roadmap

1. **Isolated Playwright Browser Worker (`>= 1 GB` Container):** Provision `browser-worker/Dockerfile` on a dedicated container host and configure `DONEPROOF_BROWSER_WORKER_URL` + `DONEPROOF_BROWSER_WORKER_TOKEN` to activate full remote headless Chromium UI/form/screenshot verification (`playwright_browser` mode) in DoneProof.
2. **Non-Owner PostgreSQL RLS Cutover:** Execute staging verification of `backend/scripts/postgres_rls_setup.sql` under a restricted `NOBYPASSRLS` application database role and switch production connections away from table-owner credentials.
3. **Production SMTP OTP Delivery:** Configure `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, and `SMTP_FROM` to enable live 6-digit email OTP verification alongside shared invitation passcodes.
4. **Milestone Acceptance Export & PR/Deployment Hooks:** Connect DoneProof final acceptance certificates and Scope Simulator approved scenarios to downloadable client handoff packages and staging PR webhook checks.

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
