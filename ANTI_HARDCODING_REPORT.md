# BriefReady V3 — Anti-Hardcoding Verification Report

**Date:** 2026-12-07  
**Branch:** `v3-dynamic-intelligence`

---

## 1. Objective

Verify that BriefReady V3 eliminated all 14 static/hardcoded AI weaknesses documented in [`HARDCODING_AUDIT.md`](./HARDCODING_AUDIT.md) without weakening legitimate deterministic safety and verification guardrails.

---

## 2. Before (V2) vs. After (V3) Comparison

| Capability | BriefReady V2 (Static / Limited) | BriefReady V3 (Dynamic & Context-Aware) | Verified By |
|---|---|---|---|
| **Clarification Questions** | Looped verbatim over `knowledge_base/*.json` `important_decisions` | Live LLM context-aware generation + domain-agnostic dynamic fallback; KB used strictly as Layer-1 RAG guidance | `test_01_distinct_website_requests`, `test_13_anti_hardcoding_and_critic_interception` |
| **Missing-Decision Resolution** | Naive substring check (`if pat in lower`) — falsely marked *"I haven't decided who will provide the photos"* as resolved | Semantic `DecisionStateTracker` with undecided-clause parsing, exclusion concept mapping, BGE embeddings & DeBERTa-v3 NLI across 7 states | `test_04_negative_exclusion_awareness`, `test_05_already_answered_elimination` |
| **Priority Assignment** | Static `critical: true/false` JSON flags + blanket `priority="high"` on extracted features | 6-factor `Dynamic Priority Engine` separating `customer_confirmed` vs `ai_suggested` priority + human-readable `priority_justification` | `test_03_dynamic_priority_variation` |
| **Question Identity & Non-Repetition** | Positional `Q-001` re-numbered each run; 45-char prefix match | Persistent semantic `decision_id` hash + BGE similarity & NLI suppression across multi-turn clarifications | `test_08_multi_turn_clarification_memory` |
| **Execution Planning** | Fixed 3 milestones (`Discovery`, `Design & Core Implementation`, `QA & Handover`), flat `T-1` fan-out | Live LLM + domain-adaptive phase-aware planner with tailored milestones, multi-hop NetworkX-validated DAG dependencies, effort & assumptions | `test_07_dynamic_execution_plan` |
| **Conflict Detection** | 5 static synonym groups & weekday-only date check | Calendar dates (`May 10` vs `May 18`, ISO dates) + BGE semantic + DeBERTa-v3 NLI contradictions + answer-vs-exclusion reversal checks | `test_06_ambiguity_and_conflict` |
| **Readiness Scoring** | Auto-awarded 100% to `design_preferences` when `total==0` | Honest dynamic applicability detection (renormalized `not_applicable` for headless APIs) + `previous_score`, `score_delta`, `change_summary` | `test_08_multi_turn_clarification_memory` |
| **Independent Accuracy Audit** | None after Stage 6 | Stages 7–8 `critic_agent.py` with bounded 1-round targeted correction (`max_correction_rounds = 1`) | `test_13_anti_hardcoding_and_critic_interception` |
| **Hero Marketing Claim** | `"100% Exact Quotes"` dark pill | `"Source-Linked · EvidenceTrace · Illustrative preview"` + live per-stage `stage_modes` badges | Screenshot `01_landing_hero.png` & `02_evidencetrace_split.png` |

---

## 3. Code-Level Anti-Hardcoding Checks

- **Zero Test-Output Templates in Production Agents:** None of the test prompts (gym, hospital, wedding photography, industrial vibration monitoring, Hinglish bakery, veterinary clinic) are hardcoded as canned response scripts; all extraction, priority scoring, decision-state tracking, and planning derive dynamically from live LLM reasoning and domain-agnostic structural/neural analysis.
- **Zero Verbatim KB Questionnaire Leakage:** Verified programmatically by `test_13_anti_hardcoding_and_critic_interception` comparing generated questions against `knowledge_base/website_development.json` (`assert generated_qs.isdisjoint(kb_verbatim_qs)` — PASSED).
- **Metamorphic Flip Sensitivity:** Verified programmatically by `test_14_metamorphic_flip_invariants` flipping positive/negative payment clauses and vague/exact timelines — outputs invert strictly in accordance with the modified input text.
