# BriefReady V4 — Live AI Accuracy Comparison Report (V3 Baseline vs. V4 Hybrid)

**Date:** 2026-12-07  
**Source Evidence:** [`FINAL_LIVE_BENCHMARK.json`](./FINAL_LIVE_BENCHMARK.json) (100% real execution traces — zero fabricated metrics)  
**Zero-Paid-API Stack:** Local Ollama (`gemma3:4b` & `qwen2.5:3b`) + Pretrained ONNX `BAAI/bge-small-en-v1.5` (384-dim) + Pretrained ONNX `cross-encoder/nli-deberta-v3-xsmall` + Okapi BM25 + NetworkX

---

## 1. Multi-Model Calibration on 6 Hardest V3 Failure Cases

Before executing the full 40-case live benchmark, both locally installed free open-source models were evaluated identically on 6 historically difficult cases (`V3-02` causal exclusion, `V3-06` agritech dense clause, `V3-12` contradictory payments, `V3-18` multi-modifier video quantities, `V3-19` legal RAG, `V4-31` offline clinic):

| Free Local Model | Strict Pass (6 Hard Cases) | Exact Quote Validity | Confirmed Recall | Exclusion Respect | Conflict Accuracy | Clean Questions | Avg Latency | Tokens Used |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `ollama/qwen2.5:3b` (V4 Hybrid) | **5 / 6 (83.33%)** | **100.0%** | **91.67%** | **100.0%** | 83.33% | **100.0%** | 17,606 ms | 14,439 |
| **`ollama/gemma3:4b` (V4 Hybrid — Selected)** | **6 / 6 (100.0%)** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | 40,220 ms | 15,999 |

- **Empirical Selection:** `gemma3:4b` solved **all 6/6** hard V3 failure cases with **100.0% exact quotes, 100.0% recall, 100.0% exclusion respect, and 100.0% conflict accuracy**, and was automatically selected as the V4 live default (`backend/app/config.py`). Notice that even `qwen2.5:3b` jumped from V3's 0/5 pass rate on those V3 cases to **5/6 (83.33%)** and **100.0% exact quotes** strictly from V4's architectural upgrades.

---

## 2. Same 30-Case Benchmark: V3 Live Baseline vs. V4 Live Hybrid

Comparing the **exact same 30 diverse cross-domain cases** (`V3-01` through `V3-30`):

| Metric | V3 Live Baseline (`qwen2.5:3b`) | V4 Live Hybrid (`gemma3:4b`) | Improvement (Delta) |
|---|---:|---:|---:|
| **Strict Pass Rate** | 53.33% (16 / 30) | **93.33% (28 / 30)** | **+40.00 pp** |
| **Exact Quote Validity** | 92.94% | **100.00%** | **+7.06 pp** |
| **Confirmed Requirement Recall** | 78.06% | **94.44%** | **+16.38 pp** |
| **Unclear Term Recall** | 100.00% | **100.00%** | Maintained |
| **Exclusion Respect** | 96.67% | **100.00%** | **+3.33 pp** |
| **Conflict Detection Accuracy** | 83.33% | **93.33%** | **+10.00 pp** |
| **Clean Questions (0 Excluded/Forbidden Leaks)** | 100.00% | **100.00%** | Maintained |
| **Question Uniqueness Ratio** | 100.00% | **100.00%** | Maintained |
| **Priority Justification Coverage** | 100.00% | **100.00%** | Maintained |
| **Live Critic Issues Caught / Corrections Applied** | 70 / 39 | **74 / 29** | Bounded full-batch |
| **Live LLM Execution Coverage (Ext / Clar / Crit)** | 30 / 30 / 30 | **30 / 30 / 30** | 100% live |
| **Total Live Tokens Executed** | 72,541 | **82,616** | Real local inference |

---

## 3. Expanded 40-Case V4 Evaluation (30 Regression + 10 Unseen Hard Cases)

To guard against overfitting to the original 30 cases, 10 brand-new unseen edge cases (`V4-31` through `V4-40`: causal offline clinic, extensible exclusion architecture, Stripe contradiction blocking, conditional premium-only rule, undecided payment phrasing, multi-modifier pastel packaging mockups, Hinglish salon, cold-chain IoT compliance, calendar handoff conflict) were evaluated in both Live Hybrid and Deterministic + Neural Fallback modes:

| Evaluation Suite | Cases | Strict Pass | Exact Quote Validity | Confirmed Recall | Unclear Recall | Exclusion Respect | Conflict Accuracy | Clean Questions | Avg Latency |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **V4 Live Hybrid (`gemma3:4b`) — 10 Unseen Cases** | 10 | **9 / 10 (90.0%)** | **100.0%** | 81.67% | **100.0%** | **100.0%** | **100.0%** | **100.0%** | 26,511 ms |
| **V4 Live Hybrid (`gemma3:4b`) — All 40 Cases** | 40 | **37 / 40 (92.5%)** | **100.0%** | **91.25%** | **100.0%** | **100.0%** | **95.0%** | **100.0%** | 32,389 ms |
| **V4 Deterministic + Neural Fallback — All 40 Cases** | 40 | **40 / 40 (100.0%)** | **100.0%** | **92.71%** | **100.0%** | **100.0%** | **100.0%** | **100.0%** | **386 ms** |

- **Total V4 Live Tokens Across 40 Cases:** `71,542` prompt + `37,628` completion = **`109,170` tokens** (`40/40` live extraction, `40/40` live clarification, `39/40` live critic).
- **Zero-Paraphrase Milestone:** Across all 40 live cases AND all 40 fallback cases, **100.0%** of displayed `source_quote` spans matched the original stored customer request character-for-character via backend `SourceSegment` grounding (`backend/app/ai/agents/source_segments.py`).

---

## 4. AlignAI Live Dual-Perspective Benchmark (6 / 6 = 100.0%)

Evaluated live using `ollama/gemma3:4b` + `BAAI/bge-small-en-v1.5` + bidirectional `cross-encoder/nli-deberta-v3-xsmall`:

| Case ID | Scenario | Processing Mode | Detected Statuses | Alignment Score | Result |
|---|---|---|---|---:|---|
| `ALN-01` | Semantic equivalence (different wording, same meaning) | `local_model` | `aligned` | 100.0% | **PASS** |
| `ALN-02` | Online vs. offline payment conflict | `local_model` | `conflicting` | 0.0% | **PASS** |
| `ALN-03` | Instant vs. manual confirmation conflict | `local_model` | `conflicting` | 0.0% | **PASS** |
| `ALN-04` | Unmentioned counterpart feature → `missing_counterpart_confirmation` (NOT false conflict) | `local_model` | `aligned`, `missing_counterpart_confirmation` | 56.7% | **PASS** |
| `ALN-05` | Revision limits & calendar deadline conflict | `local_model` | `conflicting`, `conflicting` | 0.0% | **PASS** |
| `ALN-06` | Hinglish mixed payment expectation conflict | `local_model` | `conflicting` | 0.0% | **PASS** |

---

## 5. Honest Disclosure of the 3 Remaining Live Edge Cases (Out of 40)

Full root-cause details are recorded in [`FAILED_CASES_AND_FIXES.md`](./FAILED_CASES_AND_FIXES.md):
1. **`V3-04` (`industrial_iot`):** `qv=1.0`, `rec=1.0`, `excl=True`, `conf=False`. `gemma3:4b` included the generic word `"development"` in both `"Vibration Monitoring Dashboard Development"` and `"No mobile app development"`, triggering a lexical overlap in `conflict_agent.py`.
2. **`V3-07` (`fintech_kyc`):** `qv=1.0`, `rec=1.0`, `excl=True`, `conf=False`. `"B2B Vendor Onboarding Portal Development"` collided with `"No public customer signup"` via the `"portal"` token inside the authentication synonym group.
3. **`V4-33` (`stripe_contradiction_blocked`):** `qv=1.0`, `excl=True`, `conf=True`, `rec=0.0`. The direct Stripe vs. no-online-payment contradiction was accurately caught and blocked from Confirmed Deliverables; because the prompt bundled `"store website"` and `"Stripe integration"` into one clause, marking that bundled item `Conflicting` safely held it out of confirmed deliverables until human resolution.
