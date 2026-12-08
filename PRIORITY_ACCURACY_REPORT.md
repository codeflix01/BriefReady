# BriefReady V3 — Priority Engine Accuracy & Calibration Report

**Date:** 2026-12-07  
**Module:** `backend/app/ai/agents/priority_engine.py`

---

## 1. Design Principle

BriefReady V3 eliminates static `critical: true/false` JSON flags and blanket `priority="high"` extraction defaults. Every requirement and clarification question is evaluated through a bounded, transparent, 6-factor scoring model (`[0.0, 1.0]`):

| Dimension | Weight | What It Evaluates |
|---|---|---|
| `scope_impact` | 0.22 | Governs primary deliverables, core workflows, or explicit exclusions vs. secondary/cosmetic items |
| `dependency_impact` | 0.20 / 0.22 | Blocks downstream architecture, data ingestion, content handoff, or acceptance criteria |
| `business_importance` | 0.18 / 0.14 | Direct alignment with stated project objectives and customer-facing value |
| `urgency` | 0.12 / 0.14 | Contextually modulated by tight deadlines (`ASAP`, `within 10 days`) vs. flexible timelines (`no rush`) |
| `risk_security_privacy` | 0.16 | Elevated for patient/HIPAA/medical, payments/fintech, auth/RBAC, or industrial safety/alerting scope |
| `rework_risk` | 0.12 | Likelihood of costly implementation rework if left ambiguous |

**Thresholds:** `high` ($\ge 0.66$), `medium` ($0.38 \le s < 0.66$), `low` ($< 0.38$).

---

## 2. Priority Source Separation

BriefReady V3 strictly distinguishes:
1. **`customer_confirmed` priority:** Assigned ONLY when the customer explicitly uses mandatory/urgency wording (*"must have"*, *"critical"*, *"top priority"*) or optional/deferred wording (*"nice to have"*, *"maybe later"*, *"Phase 2"*, *"if budget allows"*).
2. **`ai_suggested` priority:** Assigned with a plain-language `priority_justification` when the customer did not explicitly state priority, making clear that the priority is an AI recommendation subject to human adjustment.
3. **`clarification_urgency`:** Scored independently for each clarification question (e.g., detected contradictions score `0.95 / high`, patient privacy/compliance on a hospital portal scores `high`, while visual aesthetic preferences on a flexible brochure site score `low/medium`, whereas visual direction on a `logo_design` project elevates automatically due to high creative rework risk).

---

## 3. Verified Behavioral Scenarios (`test_03_dynamic_priority_variation`)

- **Optional/Future Clause:** *"Maybe add dark mode later if budget allows"* → classified as `unclear`, `priority="low"`, `priority_source="customer_confirmed"`, never marked `high`.
- **Healthcare Privacy vs. Brochure Studio:** Hospital appointment portal patient privacy & 10-day launch schedule trigger `high` urgency with explicit compliance/scheduling justification; flexible `$800` pottery studio brochure triggers fewer `high`-priority items and lower timeline urgency.
- **Justification Coverage:** 100% of extracted requirements and 100% of generated clarification questions include a non-empty, context-specific `priority_justification` persisted in the database and displayed in both the Instant Review Studio and Authenticated Project Workspace UI.
