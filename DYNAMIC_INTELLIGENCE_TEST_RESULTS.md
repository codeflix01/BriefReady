# BriefReady V3 — Dynamic Intelligence & Regression Test Results

**Date:** 2026-12-07  
**Branch:** `v3-dynamic-intelligence`  
**Environment:** Windows 11, Python 3.14.10 (`backend\.venv`), Node v26.13.1, Chromium (Playwright), ONNX Runtime (`BAAI/bge-small-en-v1.5`, `cross-encoder/nli-deberta-v3-xsmall`, `rapidocr-onnxruntime`)

---

## 1. Automated Verification Summary

| Test Suite | Command | Passed / Total | Duration | Status |
|---|---|---|---|---|
| **Backend V1/V2 Regression Tests** | `pytest tests/test_ai_intelligence.py tests/test_collaboration_security.py tests/test_document_and_edge_cases.py tests/test_v2_neural_and_security.py -v` | **20 / 20** | included below | **PASS** |
| **Backend V3 Dynamic Intelligence & Metamorphic Suite** | `pytest tests/test_dynamic_intelligence.py -v` | **14 / 14** | 26.57s (combined 34 tests) | **PASS** |
| **Alembic V3 Migration Verification** | `alembic upgrade head` (fresh SQLite DB: `initial_schema -> v2 -> v3`) | **3 / 3 revisions** | < 2s | **PASS** |
| **Frontend TypeScript + Vite Production Build** | `npm.cmd run build` (`tsc --noEmit && vite build`) | **0 errors** | 11.74s | **PASS** |
| **Frontend Vitest Unit Tests** | `npm.cmd test -- --run` | **3 / 3** | 10.80s | **PASS** |
| **Two-Browser Playwright E2E + V3 Screenshots** | `python scripts/e2e_two_browser_test.py` | **13 / 13 steps** | ~45s | **PASS** |

---

## 2. Detailed V3 Dynamic & Anti-Hardcoding Test Matrix (`backend/tests/test_dynamic_intelligence.py`)

| # | Test Function | Verified Property | Result |
|---|---|---|---|
| 1 | `test_01_distinct_website_requests` | Cafe vs. Gym vs. Hospital website requests generate distinct, business-specific questions; gym excludes table-reservation & payment-gateway questions; hospital asks about patient privacy/compliance | **PASS** |
| 2 | `test_02_novel_unseen_domains` | Wedding photography + printed album & industrial 12-motor vibration monitoring dashboard receive tailored domain extraction and questions | **PASS** |
| 3 | `test_03_dynamic_priority_variation` | Optional *"maybe dark mode later"* never marked `high`; hospital privacy/10-day timeline elevated; every requirement & question includes `priority_justification` | **PASS** |
| 4 | `test_04_negative_exclusion_awareness` | *"We do not need online payments because users pay at the gym reception"* captured as `negative_constraint`, absent from checklist, zero payment-gateway questions asked | **PASS** |
| 5 | `test_05_already_answered_elimination` | Already-stated budget & launch date are NOT re-asked; explicitly undecided *"I haven't decided who will provide the photos yet"* stays `unclear` and DOES generate a question | **PASS** |
| 6 | `test_06_ambiguity_and_conflict` | Calendar-date conflict (`May 10, 2026` launch vs. `May 18, 2026` photos) & positive-vs-negative Stripe contradiction both flagged with high-priority resolution questions | **PASS** |
| 7 | `test_07_dynamic_execution_plan` | Logo Design vs. AI/Industrial Telemetry produce distinct tailored milestones, multi-hop DAG dependencies (`longest_path >= 2`, `networkx.is_directed_acyclic_graph == True`), effort & assumptions, zero tasks for excluded scope | **PASS** |
| 8 | `test_08_multi_turn_clarification_memory` | Answering questions suppresses answered `decision_id`s on re-analysis, increases readiness with positive `score_delta`, and populates `what_changed` | **PASS** |
| 9 | `test_09_scope_change_intelligence` | Requesting Stripe online checkout after approving a gym project excluding online payments is classified as `contradictory_requirement` while preserving baseline | **PASS** |
| 10 | `test_10_fallback_transparency` | Offline run explicitly reports `deterministic_fallback` in `stage_modes['extraction']` and `stage_modes['clarification']`, while reporting active neural ONNX BGE & DeBERTa-v3 | **PASS** |
| 11 | `test_11_project_memory_isolation` | Zero cross-project leakage and zero freelancer-private note exposure in customer-scoped RAG retrieval | **PASS** |
| 12 | `test_12_multilingual_messy_input` | Hinglish bakery WhatsApp message detects `hinglish`, extracts `25000 INR` budget, captures `Online payment nahi chahiye` exclusion, flags `jaldi` as unclear, asks zero payment-gateway questions | **PASS** |
| 13 | `test_13_anti_hardcoding_and_critic_interception` | Generated questions have zero verbatim overlap with `website_development.json`; Independent Critic catches & fixes injected unverified quote + excluded-topic question in 1 bounded round | **PASS** |
| 14 | `test_14_metamorphic_flip_invariants` | Flipping `"online payments via Stripe"` ↔ `"do not need online payments"` and `"ASAP"` ↔ `"by 2026-09-15"` produces exact semantic, question, and readiness inversions | **PASS** |
