# BriefReady V4 — AlignAI Implementation Report (Expectation Twin & AI Scope Mediator)

**Date:** 2026-12-07  
**Branch:** `v4-alignai-production`  
**Core Modules:** `backend/app/ai/agents/alignai_agent.py`, `backend/app/routers/alignai_router.py`, `frontend/src/components/AlignAIPanel.tsx`, Alembic Revision `d4e8a921f7b2`

---

## 1. Purpose & Product Fit

**AlignAI — Dual-Perspective Expectation Intelligence** is integrated directly into the **BriefSync** collaboration workflow inside both the **Freelancer Workspace** (`AlignAI · Expectation Twin` tab) and the **Customer Portal** (`#portal-alignai` section). It prevents misunderstandings **before development starts** and explains the documented reasons for expectation mismatches neutrally—without ever fabricating statements, inventing motives, or silently changing approved briefs.

*(Note: BriefDNA, Scope Simulator, and DoneProof remain strictly reserved for Round 3 and are NOT implemented in V4.)*

---

## 2. Implemented Capabilities

### A. Expectation Twin — Independent Understanding Capture
- **Dynamic Project-Specific Prompts:** `generate_dynamic_perspective_prompts()` builds tailored prompts for Customer and Freelancer from THIS project's actual title, confirmed requirements, exclusions, and unclear items (zero fixed questionnaires).
- **Strict Independent Submission Privacy:** Enforced at the backend (`GET /api/projects/{id}/alignai`): while either participant has not yet submitted, the counterpart's submission payload returns `privacy_locked: true` with zero response content leaked, and `latest_alignment_run` remains `null`. Once both independently submit, both perspectives unlock and dual-perspective comparison executes automatically.

### B. Dual-Perspective Semantic Comparison Engine
- Combines **Live LLM semantic analysis**, **pretrained `BAAI/bge-small-en-v1.5` (384d ONNX)** claim pairing, **pretrained `cross-encoder/nli-deberta-v3-xsmall` (ONNX)** bidirectional contradiction/entailment checks, and domain-agnostic structural detectors across universal project boundaries:
  - **Semantic Equivalence:** Recognizes aligned expectations despite different wording (*"reserve appointments online"* ≈ *"schedule appointments using the website"* → `aligned`).
  - **Absence vs. Contradiction:** Features mentioned by only one party are classified as `missing_counterpart_confirmation` (never falsely labeled as rejected/conflicting).
  - **Targeted Boundary & Contradiction Detection:** Online vs. offline payments (including Hinglish), instant confirmation vs. manual staff approval, interactive/personalized deliverables vs. static display/enquiry, revision-limit conflicts, calendar-date deadline conflicts, Definition-of-Done mismatches (live production launch vs. staging/code handover), and conditional/Phase 2 scope differences.
  - **Anti-Fabrication & Anti-Motive Guard:** Every mismatch cites actual verbatim submitted statements plus the original project request evidence (`original_evidence_quote`, `original_source_code`) and never invents motives or emotions.

### C. Deterministic Transparent Alignment Score
Computed strictly mathematically (never invented by an LLM):
$$\text{Alignment Score} = \frac{\sum w_i}{N} \times 100$$
where `aligned=1.0`, `resolved=1.0`, `partially_aligned=0.5`, `missing_counterpart_confirmation=0.35`, `awaiting_clarification=0.25`, `conflicting=0.0`. Displays exact `numerator / denominator`, per-status counts, and critical unresolved mismatches separately. Never implies 100% if either party has not submitted.

### D. Neutral AI Scope Mediator & Mutual Resolution Workflow
- Retrieves authorized Hybrid RAG project memory strictly filtered by `project_id` and `viewer_role` (customers never see `freelancer_only` private notes).
- Generates strictly neutral options (`revised_wording`, `explicit_exclusion`, `deferred_decision`, `new_scope_request`, clarifications) with an explicit non-arbitration disclaimer.
- **Mutual Approval & Immutable Brief Preservation:** A proposed resolution remains `pending_counterpart_approval` until both Customer and Freelancer approve. Upon mutual approval, the finding transitions to `resolved`, the Alignment Score recalculates deterministically, and if an `approved` immutable brief exists, it remains completely untouched (identical SHA-256 `content_hash`) while a new **`Revised Draft v(N+1) (AlignAI Resolution)`** is created for mutual re-approval.
