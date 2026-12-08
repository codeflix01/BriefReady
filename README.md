# BriefReady V5 — AI-Powered Project Requirement Intelligence, Hardened AlignAI & BriefSync Collaboration Platform

> **Better requirements. Clearer expectations. Better projects.**  
> **Team Pookie:** Prasheeta Bang (Backend & Testing Integration) · Shreyas Wargude (AI Integration) · Pravarchu Thool (Frontend & UI Integration)  
> **Release:** `5.0.0` (`v5-final-round2`) — Final Independent-Audit Round 2 Release

BriefReady does **not** invent what customers want. It identifies what has been explicitly stated, what remains unclear, and what still needs to be decided — anchoring every requirement and dual-perspective comparison strictly to exact verbatim source spans (`EvidenceTrace`), pretrained ONNX neural verification, dynamic context-aware clarification (`ClarityEngine`), a shared freelancer–customer workspace (**BriefSync**), and hardened **AlignAI** (**Expectation Twin** + **Privacy-Safe Neutral AI Scope Mediator**).

BriefReady is **not** a freelancer marketplace. It connects freelancers and customers who already know each other via WhatsApp, Instagram, Gmail, or referrals.

---

## Key Capabilities (V5 Final Round 2 Architecture)

- **Instant Guest Review (Workflow A — No Login Required):** Paste any WhatsApp message, email, or DM to inspect exact-quote highlights (`EvidenceTrace`), dynamic context-aware clarification questions (`ClarityEngine`), a confirmed-only deliverables checklist, editable Markdown brief, and deterministic readiness breakdown.
- **Accuracy-First 9-Stage Hybrid Agentic AI Engine:**
  - Immutable backend **`SourceSegment` (`SEG-001..N`)** grounding (zero paraphrased quotes), atomic clause extraction with clause-bounded negation checks, feature-specific contradiction matching (zero generic-word or `"portal"` false positives), causal-reinforcement filtering, multi-modifier quantity extraction, 6-factor Dynamic Priority Engine, 7-state Semantic Decision-State Tracker, and source-aware bounded-batch Independent Critic with complete coverage telemetry (`verification_complete`, `remaining_unverified_items`).
  - Pretrained ONNX **`BAAI/bge-small-en-v1.5`** (384-dim) + Okapi BM25 + RRF (`k=60`) Hybrid RAG (strictly pre-filtered by `project_id` & `visibility`) + **`cross-encoder/nli-deberta-v3-xsmall`** ONNX NLI + **`rapidocr-onnxruntime`**.
- **Hardened AlignAI (Expectation Twin + Privacy-Safe AI Scope Mediator):**
  - **Contextual Expectation Twin:** LLM-first project-specific prompts grounded in actual requirements, exclusions, clarifications, and responsibilities (with clearly labelled `contextual_fallback` mode), strict backend privacy lock (`privacy_locked: true`) until both submit, and complete semantic batched comparison across long (>2,500-char) submissions.
  - **Strict Exact Evidence:** Immutable `CSEG/FSEG` participant spans bound to `submission_id` & `version` (zero `[:180]` fallback) + verified shared original evidence (or `"No supporting original evidence found — participant clarification required."`).
  - **Zero Private-Note Leakage:** Shared mediation queries ONLY `visibility="shared"` memory; confidential canary regression test confirms 0 private-note leaks across all customer endpoints.
  - **Idempotent Mutual Approval, Stale Version Locking & Full Structured Sync:** Row-locked idempotent `approve_resolution()` (zero duplicate drafts/notifications/memory on replay), version-bound stale-run invalidation (`is_stale`), and atomic structured synchronization of `Requirement`, `ClarificationQuestion`/`Answer`, `BriefVersion` JSON + Markdown (preserving immutable approved briefs untouched), `ChangeRequest`, `readiness_score`, and `Task`s.
- **BriefSync Collaboration, Dependencies & Security:** 26 normalized SQLAlchemy tables, **5 verified sequential Alembic migrations** (`182bdbfbc4de → e5f9b032c8d3`), complete `backend/requirements.txt` (`networkx>=3.4.0`, `psycopg[binary]>=3.2.0`, `pip check` clean), Argon2id + revocable sessions, production secret startup guard, mandatory production OTP guard (`REQUIRE_EMAIL_OTP`), SSE live sync, and measured RSS memory profiling (`444.1 MB` full ONNX / `~155 MB` lightweight Render mode).
- **100% Free & Open-Source Stack:** Local Ollama (`gemma3:4b` default, `qwen2.5:3b` supported) or optional free-tier Google Gemini (`GEMINI_API_KEY`) alongside local ONNX models — zero paid APIs.
- **Strictly Reserved for Round 3 (Not Implemented in Round 2):** **BriefDNA**, **Scope Simulator**, and **DoneProof**.

---

## Verified V5 Test & 50-Case Live Benchmark Summary ([V5_LIVE_BENCHMARK.json](./V5_LIVE_BENCHMARK.json))

- **Backend Pytest:** **60 / 60 passed** (`25.84s` on clean DB — 20 V1/V2 + 14 V3 + 7 V4 + 7 AlignAI 16-scenario + 12 V5 independent audit tests)
- **Alembic Migrations & Dependencies:** **5 / 5 sequential revisions** (`ALEMBIC_V5_EXIT=0`) · `pip check` **0 broken dependencies**
- **Frontend Build & Vitest:** `tsc --noEmit && vite build` (`briefready-frontend@5.0.0`, `5.75s`) **0 errors** · Vitest **3 / 3 passed**
- **Two-Browser Playwright E2E:** **16 / 16 steps passed** with **11 refreshed V5 screenshots** (`docs/screenshots/`)
- **50-Case Strict V5 Live Benchmark (`ollama/gemma3:4b` — 40 V4 + 10 Unseen V5):**
  - **Exact Quote Validity:** **`100.0%`** · **Confirmed Precision:** **`100.0%`** (**0** unsupported confirmations)
  - **Confirmed Recall:** **`92.33%`** (**`96.67%`** on 10 unseen V5 cases!) · **F1 Score:** **`93.73%`** (**`98.00%`** on 10 unseen V5 cases!)
  - **Exclusion Preservation:** **`100.0%`** · **Conflict Accuracy:** **`96.0%`** (**`97.5%`** on 40 V4 cases!) · **Clean Questions:** **`100.0%`**
  - **Strict V5 (100%-Recall) Pass:** **`80.0%` (40/50)** live vs. `68.0%` (34/50) neural fallback (**+12.0 pp live advantage**)
- **No-Repeated-Resolved-Questions (Live):** **PASS**
- **AlignAI V5 6-Pair Live Dual-Perspective Benchmark:** **6 / 6 (`100.0%`)**, **`100.0%`** exact participant quotes, **`100.0%`** `complete_coverage`

---

## V5 Documentation Index

- [`RUN_LOCALLY.md`](./RUN_LOCALLY.md) & [`START_BRIEFREADY.ps1`](./START_BRIEFREADY.ps1) — Startup & full verification commands
- [`DEPLOYMENT_GUIDE.md`](./DEPLOYMENT_GUIDE.md) & [`DEPLOYMENT_VERIFICATION_REPORT.md`](./DEPLOYMENT_VERIFICATION_REPORT.md) — Free-tier cloud guide & measured `444.1 MB` RSS audit
- [`V5_CRITICAL_ISSUE_TRACKER.md`](./V5_CRITICAL_ISSUE_TRACKER.md) — All 15 independent-audit defects closed with tests
- [`V5_FINAL_ACCURACY_REPORT.md`](./V5_FINAL_ACCURACY_REPORT.md) & [`V5_LIVE_BENCHMARK.json`](./V5_LIVE_BENCHMARK.json) — 50-case P/R/F1 live & fallback benchmark + AlignAI
- [`V5_SECURITY_CORRECTIONS.md`](./V5_SECURITY_CORRECTIONS.md) & [`SECURITY_AUDIT_REPORT.md`](./SECURITY_AUDIT_REPORT.md) — Zero private-note leak proof, idempotency & production guards
- [`V5_FINAL_TEST_RESULTS.md`](./V5_FINAL_TEST_RESULTS.md) & [`V5_FINAL_ACCEPTANCE_REPORT.md`](./V5_FINAL_ACCEPTANCE_REPORT.md) — 60 Pytest, 5 Alembic, 16 Playwright E2E & final acceptance matrix
- [`ALIGNAI_IMPLEMENTATION_REPORT.md`](./ALIGNAI_IMPLEMENTATION_REPORT.md) · [`ALIGNAI_TEST_RESULTS.md`](./ALIGNAI_TEST_RESULTS.md) · [`DATABASE_VERIFICATION_REPORT.md`](./DATABASE_VERIFICATION_REPORT.md)
- [`FAILED_CASES_AND_FIXES.md`](./FAILED_CASES_AND_FIXES.md) · [`KNOWN_LIMITATIONS.md`](./KNOWN_LIMITATIONS.md) · [`ROUND_2_SUBMISSION_ANSWERS.md`](./ROUND_2_SUBMISSION_ANSWERS.md) · [`AI_ASSISTANCE_DISCLOSURE.md`](./AI_ASSISTANCE_DISCLOSURE.md) · [`THIRD_PARTY_NOTICES.md`](./THIRD_PARTY_NOTICES.md)
