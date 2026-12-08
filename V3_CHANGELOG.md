# BriefReady V3 — Changelog (V2 → V3 Dynamic Context-Aware Intelligence Upgrade)

**Branch:** `v3-dynamic-intelligence`  
**Base Commit:** V2 (`28e9aa9`)  
**Team:** Team Pookie (Prasheeta Bang, Shreyas Wargude, Pravarchu Thool)

---

## Summary of V3 Upgrades

BriefReady V3 preserves the entire V2 Editorial Modernism UI, 22-table normalized database schema, authentication/RBAC/OTP security, Hybrid RAG, RapidOCR, and BriefSync collaboration workflow while **eliminating static, repetitive, and context-insensitive AI behavior** across every agent stage.

### 1. New V3 Intelligence Modules
- **`backend/app/ai/agents/priority_engine.py`** — Dynamic Context-Aware Priority Engine computing bounded, normalized 6-factor scores (`scope_impact`, `dependency_impact`, `business_importance`, `urgency`, `risk_security_privacy`, `rework_risk`) with explicit human-readable `priority_justification`, strictly separating `customer_confirmed` priority from `ai_suggested` priority.
- **`backend/app/ai/agents/decision_state_agent.py`** — Semantic Decision-State & Exclusion Tracker replacing brittle substring matching with 7 explicit decision states (`confirmed`, `unclear`, `missing`, `deferred`, `not_applicable`, `contradicted`, `awaiting_approval`), persistent semantic `decision_id` hashing, undecided-clause detection (*"I haven't decided who will provide the photos"*), and BGE + DeBERTa-v3 NLI verification.
- **`backend/app/ai/agents/critic_agent.py`** — Stages 7 & 8 Independent Critic / Audit & Bounded Single-Round Correction (`max_correction_rounds = 1`) catching unverified confirmed quotes, vague-term leakage, exclusion leakage, redundant questions, and already-answered questions.

### 2. Upgraded Dynamic Agents & 9-Stage Orchestrator
- **`clarity_agent.py`:** Replaced static `knowledge_base/*.json` questionnaire loop with Live LLM context-aware question generation + domain-agnostic dynamic fallback + pre-display filter (rejecting already-answered, excluded, deferred, duplicate, or feature-inventing questions). Knowledge base JSON files are now strictly Layer-1 RAG reference guidance.
- **`extraction_agent.py`:** Domain-agnostic live LLM prompt + expanded NLP fallback covering unfamiliar/hybrid/Hinglish domains, explicit exclusions (including in-person/offline phrasing like *"users pay at the gym reception"*), undecided statements, conditional/optional clauses, and dynamic priority scoring (removing blanket `priority="high"`).
- **`planning_agent.py`:** Replaced hardcoded 3-milestone template with Live LLM-first + domain-adaptive phase-aware planner generating tailored milestones, multi-hop task dependencies validated via `networkx.is_directed_acyclic_graph()`, `estimated_effort`, `assumptions`, and zero tasks for excluded/unconfirmed scope.
- **`conflict_agent.py`:** Added calendar-date conflict parsing (`May 10` vs `May 18`, ISO dates), domain-agnostic BGE semantic + DeBERTa-v3 NLI positive-vs-negative contradiction checks, and clarification-answer-vs-exclusion reversal checks.
- **`readiness_agent.py`:** Removed automatic 100% credit for unaddressed `design_preferences`, added dynamic `not_applicable` detection for non-visual backend/API projects with weight renormalization, and added `previous_score`, `score_delta`, and `change_summary`.
- **`scope_change_agent.py`:** Upgraded with BGE semantic similarity + DeBERTa-v3 NLI exclusion checks and downstream `TaskDependency` graph propagation.
- **`assistant_agent.py`:** Replaced 5 brittle static `if/elif` fallback buckets with live LLM + dynamic RAG/entity-grounded synthesis.
- **`nlp_category_agent.py`:** Added Hinglish/multilingual cue support (`chahiye`, `nahi chahiye`, `jaldi`, `25000 INR`), hybrid `domain_profile` (`primary_category`, `secondary_categories`, `inferred_business_domain`, `is_hybrid`), and undecided-clause extraction.
- **`orchestrator.py`:** Upgraded to full 9-stage bounded state graph recording granular per-stage `stage_modes`, `critic_summary`, `domain_profile`, `decision_states`, and `what_changed`.
- **`llm_provider.py`:** Added bounded `num_predict: 900` on local Ollama requests to prevent runaway generation latency.

### 3. Database Migration & API Additions
- Added Alembic revision **`c3a9f812b4e1_v3_dynamic_intelligence_fields.py`** (cleanly verified `initial_schema -> v2 -> v3`) adding `stage_modes`, `critic_summary`, `domain_profile` (`analysis_runs`); `priority_source`, `priority_justification`, `verification_label` (`requirements`); `decision_id`, `priority_justification`, `affected_deliverables`, `related_requirement_ids`, `generation_mode` (`clarification_questions`); and `estimated_effort`, `assumptions` (`tasks`).

### 4. Frontend Transparency & Accuracy UI Updates (V2 Editorial UI Preserved)
- **`GeometricArt.tsx`:** Removed misleading `"100% Exact Quotes"` hero pill; replaced with `"Source-Linked · EvidenceTrace · Illustrative preview"`.
- **`LandingReviewPage.tsx`, `EvidenceCanvas.tsx`, `ReadinessPanel.tsx`, `ProjectWorkspacePage.tsx`:** Surfaced per-stage `stage_modes` badges (live vs fallback), `what_changed` diff banner, readiness `score_delta`, qualitative verification labels (`Evidence verified`, `Needs clarification`, `Conflicting`), and dynamic `priority_justification` + `affected_deliverables` on every question and requirement.
