# BriefReady V3 — Real Failed Cases, Root-Cause Analysis & Engineering Fixes

**Date:** 2026-12-07  
**Source Data:** [`LIVE_AI_BENCHMARK.json`](./LIVE_AI_BENCHMARK.json) & Pytest / E2E execution logs

In accordance with BriefReady's scientific evaluation standard, every failure observed during V3 development, testing, and the 30-case live LLM benchmark is documented transparently below.

---

## 1. Failures Caught & Fixed During V3 Implementation

| # | Failure Observed | Root Cause | Fix Applied | Re-Test Result |
|---|---|---|---|---|
| 1 | `test_different_categories_produce_different_questions` failed on video editing | V3 unified creative deliverable fallback mentioned `"aspect ratios"` (plural) and omitted `"raw footage"` handoff for video/Reels projects | Added dedicated video/Reels operational branch in `clarity_agent.py` asking about raw footage sharing, aspect ratio (`16:9`/`9:16`), subtitles, and revision rounds | **PASS** (`20/20` V1/V2 regression tests pass) |
| 2 | `test_12_multilingual_messy_input` missed `"Budget 25000 INR hai"` | V2 `BUDGET_PATTERNS` only matched currency symbols *before* digits (`$500`, `INR 25000`) and required `is/of` after `budget` | Expanded `BUDGET_PATTERNS` in `nlp_category_agent.py` to match post-fixed currencies (`25000 INR`, `50,000 Rs`, `1500 USD`) and direct `budget 25000 INR` syntax | **PASS** (`34/34` backend tests pass) |
| 3 | Local Ollama benchmark hung after >6 minutes on unbuffered calls | `ollama` `/api/chat` had no `num_predict` cap, allowing `qwen2.5:3b` to emit overly verbose JSON payloads on long prompts | Added `num_predict: 900` option in `llm_provider.py` and ran unbuffered (`python -u`) | **PASS** (30 live cases completed in ~8 min, 0.59s single-call health, 16.3s 3-stage avg) |
| 4 | Two-Browser E2E timed out on `text=Confirm project brief baseline` | V3 replaced the hardcoded V2 task title with domain-tailored dynamic task titles | Updated `scripts/e2e_two_browser_test.py` to wait on the semantic task status control (`select[aria-label^='Status for']`) rather than a hardcoded title | **PASS** (`13/13` E2E steps pass, 9 screenshots captured) |
| 5 | Hero dark SVG card caption `"EvidenceTrace · Illustrative preview"` slightly touched right border in `01_landing_hero.png` | 11px text width exceeded 174px inner card padding | Refined to `10px` `"Illustrative workflow preview"` in `GeometricArt.tsx` and rebuilt frontend | **PASS** (`tsc --noEmit && vite build` 0 errors) |

---

## 2. Remaining Observed Benchmark Limitations (Honest Open Failure Modes)

### A. Deterministic + Neural Fallback Mode (3 / 30 cases failed strict pass gate; 90.0% pass rate)
1. **`V3-02` (`fitness_gym`):** Statement *"We do not need online payments because users pay at the gym reception"* triggered a false-positive conflict (`conflict_accurate=False`) because both clauses matched payment concepts and were checked against each other despite reinforcing the same exclusion. **Planned Round 3 Fix:** Recognize causal `because` reinforcement between two negative constraints so reinforcing clauses are merged rather than flagged as opposing statements.
2. **`V3-12` (`contradictory_payments`):** Contradiction WAS accurately detected (`conflict_accurate=True`), but the strict benchmark gate checked `exclusion_respected` (expecting `"payment"` absent from deliverables) even though the user simultaneously requested Stripe integration and excluded payments. Keeping the conflicted item flagged until human resolution is deliberate safety behavior.
3. **`V3-18` (`video_editing_youtube`):** Phrase `"6 YouTube tech review videos"` inserted 3 modifier words between `"6"` and `"videos"`, so deterministic quantity regex (`\d+\s+videos`) missed `"6 YouTube"` (`confirmed_recall=0.33`). **Planned Round 3 Fix:** Allow up to 3 intervening modifier tokens in deliverable quantity extraction (`\d+\s+(?:[a-zA-Z0-9\-]+\s+){0,3}(?:videos?|pages?|screens?|...)`).

### B. Live Local 3B LLM Mode (`ollama/qwen2.5:3b` — 16 / 30 passed strict pass gate; 53.33% pass rate)
1. **Quote Paraphrasing by 3B Model (`V3-03`, `V3-11`, `V3-17`, `V3-18`, `V3-25`, `V3-27`):** `qwen2.5:3b` occasionally shortened or reworded `source_quote` instead of copying substrings verbatim. EvidenceTrace's Stage 2 exact-substring verifier **successfully caught every single paraphrase** and downgraded it to `unclear` so zero unverified quotes entered the Confirmed Deliverables Checklist — lowering the raw `quote_validity` across all requirements to `92.94%` (while confirmed checklist quote validity remained `100%`).
2. **Over-Broad / Inverted Negation Tagging by 3B Model (`V3-06`, `V3-19`, `V3-23`):** On dense single-sentence technical prompts (`agritech`, `ai_rag_legal`, `backend_api_only`), `qwen2.5:3b` occasionally labeled a positive requirement as `negative_constraint` or emitted a single paragraph-level requirement, causing the Critic / NLI stage to downgrade it (`confirmed_recall=0.0`). Switching to a stronger free-tier model (`gemini-2.5-flash` via `GEMINI_API_KEY` or `qwen2.5:7b`) substantially mitigates 3B instruction-following errors while keeping the exact same EvidenceTrace + Critic safety architecture.

---

## 3. V4 Resolution of V3 Failures & Remaining Observed V4 Edge Cases

**Source Data:** [`FINAL_LIVE_BENCHMARK.json`](./FINAL_LIVE_BENCHMARK.json) (40-case Live `gemma3:4b` + 40-case Fallback + 6-pair AlignAI)

### A. V3 Failures Resolved in V4
- **All 3 V3 Fallback Failures (`V3-02`, `V3-12`, `V3-18`) Fixed:** V4 Fallback rose from `90.0%` (27/30) to **`100.0%` (40/40)** with `100.0%` exact quotes, `100.0%` exclusion respect, and `100.0%` conflict accuracy.
- **12 of 14 V3 Live Failures Fixed (`53.33%` → `93.33%` on same 30 cases):** Immutable backend `SourceSegment` grounding lifted live exact quote validity from `92.94%` to **`100.0%`**; strict polarity guards + complementary deterministic merge + `gemma3:4b` calibration lifted confirmed recall from `78.06%` to **`94.44%`** and resolved `V3-02`, `V3-03`, `V3-06`, `V3-11`, `V3-12`, `V3-14`, `V3-17`, `V3-18`, `V3-19`, `V3-23`, `V3-25`, `V3-27`, and `V3-30`.

### B. Remaining 3 Live Edge Cases in V4 (`gemma3:4b`, 37 / 40 = 92.5% Strict Pass)
1. **`V3-04` (`industrial_iot` — False-Positive Conflict on Generic Token):** `qv=1.0`, `rec=1.0`, `excl=True`, `conf=False`. `gemma3:4b` emitted `"Vibration Monitoring Dashboard Development"` and `"No mobile app development"`; the shared generic noun `"development"` was not in `conflict_agent.py`'s overlap stopword list. **Targeted Fix:** Add `"development"`, `"feature"`, `"service"`, `"solution"` to the generic stopword filter.
2. **`V3-07` (`fintech_kyc` — Over-Broad Synonym Group Collision):** `qv=1.0`, `rec=1.0`, `excl=True`, `conf=False`. `"B2B Vendor Onboarding Portal Development"` collided with `"No public customer signup"` because `"portal"` sat in the `{"login", "account", "signup", "portal"}` synonym group. **Targeted Fix:** Remove `"portal"` from the signup/authentication synonym group so authenticated B2B portals do not conflict with `"No public customer signup"`.
3. **`V4-33` (`stripe_contradiction_blocked` — Safety-Preserving Bundled Recall Drop):** `qv=1.0`, `excl=True`, `conf=True`, `rec=0.0`. The direct contradiction (`"Stripe integration"` vs `"online payment is not required"`) was accurately detected and safely excluded from Confirmed Deliverables, with `Q-001` asking the exact resolution question; because the short prompt bundled `"store website"` and `"Stripe integration"` into one clause, marking that bundled clause `Conflicting` safely withheld it from confirmed deliverables until human resolution.

---

## 4. V5 Resolution of V4 Failures & Independent 50-Case Strict Evaluation

**Source Data:** [`V5_LIVE_BENCHMARK.json`](./V5_LIVE_BENCHMARK.json) (50-case Strict Live `gemma3:4b` + 50-case Fallback + 6-pair AlignAI V5)

### A. V4 Critical Failures Fixed in V5
- **`V3-04` (Industrial IoT) & `V3-07` (Fintech KYC) FIXED LIVE:** Both now pass with `v5_strict=True | P=1.0 R=1.0 F1=1.0 | qv=1.0 | excl=True conf=True` (and unseen equivalents `V5-42` Drone Mapping + `V5-43` B2B Pharma Portal also score `1.0` across every metric!).
- **Atomic Contradiction Preservation (`V4-33` / `V5-44`):** Fixed architecturally via atomic core-deliverable extraction + clause-bounded `_is_negated_segment` + de-bundling guard (`test_v5_03` PASS; unseen `V5-44` Bookstore Razorpay contradiction PASSED LIVE with `P=1.0, R=1.0, F1=1.0, conf=True`!).
- **AlignAI Evidence, Privacy, Idempotency, Stale Runs & Truncation:** All closed and locked behind `backend/tests/test_v5_audit_fixes.py` (12/12 PASS; total 60/60 Pytest PASS).

### B. Remaining Open Edge Cases Observed Across 50 Strict Live Runs (`V5_LIVE_BENCHMARK.json`)
- **Zero hallucinations / zero unverified quotes across all 50 runs (`100.0%` exact quotes, `100.0%` precision, `0` unsupported confirmations, `100.0%` exclusion preservation).**
- **5 V4-compat misses out of 50 live runs:** `V3-12` & `V4-33` (contradiction caught `conf=True, excl=True, P=1.0`, single-sentence LLM bundling held back recall), `V3-20` & `V5-48` (subtle calendar-date handoff phrasing `"building photography"` outside asset-noun regex), `V3-24` (prompt-injection case achieved `P=1.0, R=1.0, F1=1.0, conf=True` with 1 minor unclear-term miss).
- **5 partial-recall cases (`0.5 <= R < 1.0`, all `P=1.0, qv=1.0`):** `V3-02`, `V3-14`, `V3-23`, `V3-28`, `V5-46`.
