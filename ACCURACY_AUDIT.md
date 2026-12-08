# BriefReady V3 — 9-Stage Accuracy Architecture Audit

**Date:** 2026-12-07  
**Branch:** `v3-dynamic-intelligence`  
**Orchestrator:** [`backend/app/ai/orchestrator.py`](./backend/app/ai/orchestrator.py)

---

## 1. End-to-End 9-Stage Accuracy Pipeline

| Stage | Module | Role | Verification / Failure Guard | Live / Fallback Attribution |
|---|---|---|---|---|
| **Stage 1** | `security/auth.py` | Input Validation & Prompt Injection Defense | Rejects empty / >25k char requests; flags instruction-override attacks | Deterministic guardrail |
| **Stage 2** | `nlp_category_agent.py` | Multilingual NLP & Hybrid Domain Profile | Preserves exact char offsets; detects Hinglish, undecided clauses, calendar dates, hybrid categories | Deterministic NLP |
| **Stage 3** | `rag_engine.py` | Hybrid RAG Retrieval (BM25 + BGE 384d + RRF) | Layer 1 strictly marked `guidance_only_not_customer_confirmed`; Layer 2 pre-filtered by `project_id` & `visibility` | Neural (`BAAI/bge-small-en-v1.5`) + BM25 |
| **Stage 4** | `extraction_agent.py` + `priority_engine.py` | Dynamic Requirement Extraction & 6-Factor Priority Engine | Never invents features; separates `customer_confirmed` vs `ai_suggested` priority with rationale | `stage_modes["extraction"]` (`live_ollama`/`live_gemini`/`deterministic_fallback`) |
| **Stage 5** | `evidencetrace_agent.py` | 6-Step EvidenceTrace Verification | Verifies exact physical substring, char offsets `[start:end]`, negation polarity, vague guard, and DeBERTa-v3 NLI entailment/contradiction | Neural (`cross-encoder/nli-deberta-v3-xsmall`) + Deterministic |
| **Stage 6** | `conflict_agent.py` | Semantic & Calendar Conflict Detection | Catches weekday & calendar date conflicts, budget conflicts, BGE+NLI positive-vs-negative contradictions, and answer reversals | Neural (BGE + DeBERTa-v3) + Deterministic |
| **Stage 7** | `clarity_agent.py` + `decision_state_agent.py` | Dynamic Context-Aware Clarification & Decision-State Filter | Pre-display filter drops already-answered, excluded, deferred, duplicate, or feature-inventing questions; persistent `decision_id` | `stage_modes["clarification"]` (`live_ollama`/`live_gemini`/`deterministic_fallback`) |
| **Stage 8** | `critic_agent.py` | Independent Critic & Bounded 1-Round Correction | Audits quotes, vague leakage, exclusion leakage, redundant/excluded questions; bounded `max_correction_rounds = 1` | `stage_modes["critic"]` (`live_ollama_critic`/`deterministic_nli_critic`) |
| **Stage 9** | `readiness_agent.py` + `brief_agent.py` | Context-Aware Readiness & Confirmed-Only Brief | Renormalizes `not_applicable` dimensions; confirmed-only deliverables checklist; marks open fields `To be confirmed` | Deterministic auditable math |

---

## 2. Accuracy Guarantees vs. Non-Claims

- **Guaranteed by Deterministic + Neural Enforcement:**
  1. Every requirement displayed in the Confirmed Deliverables Checklist has `exact_match_verified == True` against the unmodified source text and is not a `negative_constraint`.
  2. Every clarification question passes `DecisionStateTracker` and `critic_agent` pre-display filtering so excluded topics and previously answered `decision_id`s are suppressed.
  3. Every generated execution plan is validated as an acyclic DAG (`networkx.is_directed_acyclic_graph`) and contains zero tasks for excluded scope.
  4. Per-stage execution modes (`stage_modes`) are always exposed honestly — fallback stages are never disguised as live LLM outputs.
- **Explicit Non-Claim:** BriefReady does **not** claim universal 100% AI accuracy across all natural-language edge cases or small local LLMs. All measured error modes on `qwen2.5:3b` and fallback mode are published openly in [`LIVE_LLM_EVALUATION_REPORT.md`](./LIVE_LLM_EVALUATION_REPORT.md) and [`FAILED_CASES_AND_FIXES.md`](./FAILED_CASES_AND_FIXES.md).
