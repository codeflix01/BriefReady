# BriefReady V3 — Dynamic Question Quality & Context-Awareness Evaluation

**Date:** 2026-12-07  
**Module:** `backend/app/ai/agents/clarity_agent.py` + `decision_state_agent.py`

---

## 1. Real Live-Generated Sample Questions Across Distinct Domains (`ollama/qwen2.5:3b`)

The following outputs were captured verbatim from [`LIVE_AI_BENCHMARK.json`](./LIVE_AI_BENCHMARK.json) during live local LLM execution (zero templates copied):

| Case ID | Domain | Customer Request Summary | Actual Live-Generated Question(s) | Forbidden / Excluded Leaks |
|---|---|---|---|---|
| `V3-01` | Cafe Website | Menu, table reservations, mobile, modern, premium, ASAP | *"Could you provide more details on what you mean by 'look premium' for the website? Do you have specific design references or brand assets in mind?"* | **0** |
| `V3-02` | Fitness Gym | Trainer schedules, yoga/HIIT class booking, membership tiers, **no online payments** | *"Will members be able to view membership tiers on the website?"* · *"Will members be able to browse and book trainer schedules on the website?"* | **0** *(no payment gateway asked!)* |
| `V3-03` | Hospital Portal | Multi-specialty doctor selection, consultation slots, secure patient intake, 2 weeks | *"Does the software need to integrate with existing APIs/databases or migrate legacy data?"* | **0** |
| `V3-04` | Industrial IoT | Vibration monitoring dashboard for 12 factory motors, sensor alerts, **no mobile app** | *"How should the threshold alerts be configured to ensure they are triggered accurately based on the vibration data?"* · *"How should the live health status of the motors be displayed on the dashboard?"* | **0** *(no app store/mobile asked!)* |
| `V3-05` | Wedding Photography | 2-day ceremony, printed album, private online gallery, cinematic look, $3,200 | *"Could you provide some reference links or examples of cinematic visual style you are looking for in the wedding photography?"* | **0** |

---

## 2. Quantitative Question Quality Metrics (30 Diverse Cases)

| Metric | Live LLM (`qwen2.5:3b`) | Deterministic + Neural Fallback |
|---|---:|---:|
| **Question Uniqueness Ratio** | **100.0% (1.0000)** | **84.26%** |
| **Excluded / Forbidden Feature Leakage Rate** | **0.0% (30/30 clean)** | **0.0% (30/30 clean)** |
| **Questions Carrying Explicit `priority_justification`** | **100.0%** | **100.0%** |
| **Verbatim Copy of Static KB JSON Questionnaire** | **0.0%** | **0.0%** |
| **Multi-Turn Answered Question Repetition (`test_08`)** | **0.0% (0 repeated)** | **0.0% (0 repeated)** |
| **Undecided Photo Ownership Correctly Kept Open (`test_05`)** | **Verified** | **Verified** |
