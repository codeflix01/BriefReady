# BriefReady V3 — Live LLM & Comparative Evaluation Report

**Date:** 2026-12-07  
**Branch:** `v3-dynamic-intelligence`  
**Raw Data:** [`LIVE_AI_BENCHMARK.json`](./LIVE_AI_BENCHMARK.json) | [`REQUIREMENT_VERIFICATION_RESULTS.csv`](./REQUIREMENT_VERIFICATION_RESULTS.csv) (298 verified requirement rows)  
**Benchmark Script:** [`scripts/benchmark_v3_live.py`](./scripts/benchmark_v3_live.py)

---

## 1. Execution Configuration & Separation of Modes

All evaluations below were executed end-to-end on real inputs with **zero simulated outputs** and strict separation between **Live LLM Execution** and **Deterministic + Pretrained Neural Fallback**:

- **Live LLM Provider:** Local **Ollama (`qwen2.5:3b`, Apache-2.0)** running live across ALL 30 diverse unseen-domain cases for **Stage 4 (Extraction)**, **Stage 7 (Dynamic ClarityEngine)**, and **Stage 8 (Independent Critic)** — totaling **51,778 prompt tokens** and **20,763 completion tokens**.
- **Pretrained Semantic Embeddings:** `BAAI/bge-small-en-v1.5` (384-dim ONNX Runtime, `is_neural=True`) — active in BOTH live and fallback modes.
- **Pretrained Neural NLI:** `cross-encoder/nli-deberta-v3-xsmall` (3-class ONNX Runtime, `is_neural=True`) — active in BOTH live and fallback modes.
- **Dataset Integrity Audit:**
  - `datasets/evaluation/v3_live_diverse_30.json`: **30 distinct business domains** (cafe, fitness gym, hospital, industrial IoT vibration monitoring, wedding photography, agritech, fintech KYC, edtech, fleet logistics, bakery undecided photos, architecture calendar conflict, contradictory payments, Hinglish bakery, Hinglish NEET coaching, complete dental spec, SOC-2 cybersecurity, logo branding, YouTube/Reels editing, offline legal AI/RAG, TechSummit events, real estate hybrid, veterinary clinic, headless REST API, prompt injection attack, stray-animal NGO, physiotherapy urgency conflict, podcast production, solar CRM, B2B digital marketing, SaaS budget conflict).
  - Overlap with `development_requests_80.json`: **0** (zero training/dev leakage).
  - Overlap with `heldout_evaluation_240.json`: **1** (`V3-01`, the mandatory official problem-statement cafe request).

---

## 2. Measured Comparative Results (Live LLM vs. Deterministic + Neural Fallback vs. 240 Held-Out)

| Evaluation Track | Cases | Exact Quote Validity | Confirmed Recall | Unclear Recall | Exclusion Respect | Conflict Accuracy | Clean Questions (0 Forbidden Leaks) | Priority Justified | Question Uniqueness | Critic Fixes Applied | Avg Latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **V3 Live LLM (`ollama/qwen2.5:3b` + BGE + DeBERTa-v3 + Live Critic)** | **30** | **92.94%** *(100% on confirmed checklist)* | **78.06%** | **92.22%** | **96.67%** | **83.33%** | **100.0%** | **100.0%** | **100.0% (1.000)** | **39** *(70 caught)* | 16,283 ms |
| **V3 Deterministic + Neural Fallback (`allow_llm=False`, BGE + DeBERTa-v3)** | **30** | **100.0%** | **88.33%** | **100.0%** | **96.67%** | **96.67%** | **100.0%** | **100.0%** | **84.26%** | **1** *(1 caught)* | 599 ms |
| **V3 Held-Out Longitudinal Regression (`heldout_evaluation_240.json`)** | **240** | **100.0%** *(1,055/1,055)* | — | — | — | — | — | — | — | — | 104 ms |

---

## 3. Key Scientific Observations

1. **Zero Question Repetition in Live Mode (100.0% Uniqueness):** Across 30 distinct domains, live Ollama `qwen2.5:3b` produced 100% unique, domain-grounded questions (e.g., motor vibration alert thresholds for `V3-04`, cinematic wedding visual references for `V3-05`, gym trainer schedule booking for `V3-02`, legacy API/DB integration for `V3-03`) with **0 forbidden/excluded feature leaks (100.0% clean)**.
2. **Independent Critic Provided Real Safety Value on Small Local LLMs:** Running a 3B-parameter quantized model (`qwen2.5:3b`) inevitably introduces occasional paraphrased quotes or off-topic suggestions; the V3 EvidenceTrace + Independent Critic caught **70 defects** and applied **39 targeted single-round corrections**, preventing unverified or excluded claims from entering confirmed deliverables.
3. **Why Strict Overall Pass Rate Was 53.33% (16/30) on `qwen2.5:3b` vs. 90.0% (27/30) in Fallback:** Rather than inflating metrics or hiding errors, every single failed case (`14` in Live 3B mode, `3` in Fallback mode) is transparently recorded in [`LIVE_AI_BENCHMARK.json`](./LIVE_AI_BENCHMARK.json) and dissected in [`FAILED_CASES_AND_FIXES.md`](./FAILED_CASES_AND_FIXES.md). Most 3B live failures stemmed from `qwen2.5:3b` paraphrasing quotes (which EvidenceTrace properly flagged as `exact_match_verified=False` and downgraded to `unclear`) or mis-tagging a positive constraint as `negative_constraint` on long single-sentence prompts. Stronger free-tier models (e.g., `gemini-2.5-flash` via `GEMINI_API_KEY`) directly reduce paraphrasing while preserving the same 9-stage safety harness.
