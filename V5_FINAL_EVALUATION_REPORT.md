# BriefReady V5 — Consolidated Final Evaluation Report (Authoritative Round 2 Freeze)

**Release:** BriefReady V5 (`5.0.0`) · **Audit Freeze Date:** December 2026  
**Supersedes:** Historical V1–V4 snapshots indexed separately in `docs/evaluation/HISTORICAL_INDEX.md`.  
**Scientific Integrity Disclosure:** BriefReady V5 uses **pretrained** open-source neural models (`BAAI/bge-small-en-v1.5`, `cross-encoder/nli-deberta-v3-xsmall`, `rapidocr-onnxruntime`, `faster-whisper-tiny`) and live LLM inference (`ollama/gemma3:4b` local default or free-tier `gemini-2.5-flash`). **No custom model training, fine-tuning, or live weight learning is claimed.** Live LLM runs and Deterministic + ONNX Neural fallback runs are always reported separately. Held-out benchmark labels were **never** modified to inflate scores.

---

## 1. Active Runtime Stack & Inference Modes

| Layer | Active Component | Mode / Disclosure |
|---|---|---|
| **Live Local LLM (Tested)** | `ollama / gemma3:4b` (GPU local) | Live generative extraction, clarification, critic, AlignAI mediation, and multimodal vision observations |
| **Optional Free Cloud LLM** | Google Gemini `gemini-2.5-flash` (configured via `GEMINI_API_KEY`) | Ready for production cloud deployment; not provisioned on local build laptop |
| **Neural Semantic Embeddings** | `BAAI/bge-small-en-v1.5` (384-dim ONNX via FastEmbed) | Pretrained; combined with Okapi BM25 via Reciprocal Rank Fusion (`k=60`) |
| **Neural NLI Entailment & Contradiction** | `cross-encoder/nli-deberta-v3-xsmall` (ONNX) | Pretrained; verifies semantic entailment and cross-clause contradiction |
| **OCR & Multimodal Vision** | `rapidocr-onnxruntime` + `ollama/gemma3:4b` vision | Free local OCR + vision observations transparently separated from confirmed facts |
| **Audio Transcription** | `faster-whisper` (`tiny`, CPU `int8`) + `PyAV` (`av` 16 kHz PCM) | Free local transcription with `[MM:SS - MM:SS]` timestamps & mandatory speaker consent |
| **Deterministic + ONNX Fallback** | `briefready-v4-hybrid-fallback` | Automatic resilience mode when LLM is unavailable/malformed; transparently disclosed in API metadata and UI |

---

## 2. Held-Out 50-Case Live Evaluation (`V5_LIVE_BENCHMARK.json` — Unchanged Labels)

Evaluated strictly on **50 held-out cases** (`30` V3 cases + `10` V4 cases + `10` independent unseen V5 cases `V5-41..V5-50`) using live `ollama/gemma3:4b` + ONNX BGE + ONNX DeBERTa-v3 NLI, compared transparently against the Deterministic + ONNX Neural fallback on the same 50-case set:

| Metric | Live LLM (`ollama/gemma3:4b` + ONNX) — All 50 Cases | Live LLM (`ollama/gemma3:4b`) — 10 Unseen V5 Cases | Deterministic + ONNX Fallback — All 50 Cases (Re-Verified) |
|---|---:|---:|---:|
| **Confirmed Requirement Precision** | **100.0%** | **100.0%** | **100.0%** |
| **Unsupported Confirmation Rate** | **0.0%** (`0` items) | **0.0%** (`0` items) | **0.0%** (`0` items) |
| **Confirmed Requirement Recall** | **92.33%** | **96.67%** | **85.67%** |
| **Confirmed F1 Score** | **93.73%** | **98.00%** | **89.88%** |
| **Exact Source Quote Validity** | **100.0%** | **100.0%** | **100.0%** |
| **Unclear / Ambiguity Recall** | **95.0%** | **95.0%** | **100.0%** |
| **Exclusion Respect (Negative Constraints)** | **100.0%** | **100.0%** | **100.0%** |
| **Conflict Detection Accuracy** | **96.0%** (`97.5%` on 40 V4) | **90.0%** | **100.0%** |
| **Clean Questions (0 Exclusion Leaks)** | **100.0%** | **100.0%** | **100.0%** |
| **Critic Verification Complete** | **100.0%** | **100.0%** | **100.0%** |
| **Strict V5 100%-Recall Pass Rate** | **80.0%** (`40/50`) | **80.0%** (`8/10`) | **68.0%** (`34/50`) |
| **V4-Compat Pass Rate** | **90.0%** (`45/50`) | **90.0%** (`9/10`) | **94.0%** (`47/50`) |
| **Mean Processing Latency** | **36,280.9 ms** (`36.3s`) | **74,439.6 ms** (long unseen cases) | **396.5 ms** (`0.4s`) |

**Honest Failure Retention:** In the live 50-case benchmark, 5 cases missed V4-compat strict thresholds (`V3-12`, `V3-20`, `V3-24`, `V4-33` prior to final atomic Stripe fix, `V5-48`) and 10 missed strict 100%-recall (`V3-02`, `V3-12`, `V3-14`, `V3-20`, `V3-23`, `V3-24`, `V3-28`, `V4-33`, `V5-46`, `V5-48`). All failed case IDs are retained unmodified in `V5_LIVE_BENCHMARK.json`. Subsequent targeted regression tests (`test_v5_01`–`test_v5_03`) verified fixes for `V3-04`, `V3-07`, and `V4-33` Stripe isolation.

---

## 3. Fresh 6-Category Live Compliance Evaluation (`docs/evaluation/v5_final_compliance_metrics.json`)

Executed live across **6 distinct non-demo project categories** (`MC-01..MC-06`) on the final frozen V5 codebase (`ollama/gemma3:4b` + ONNX BGE + ONNX DeBERTa-v3 NLI):

| Metric | Measured Result (`MC-01..MC-06`) | Notes |
|---|---:|---|
| **Pydantic Schema Validation (`AnalysisResultOut`)** | **100.0%** (`6/6`) | Zero schema failures |
| **Exact Source Quote Validity** | **100.0%** (`37/37` requirements) | Zero fabricated quotes |
| **Unsupported Confirmation Rate** | **0.0%** (`0/37`) | Zero unbacked confirmations |
| **Duplicate Question Rate (Jaccard >= 0.72)** | **0.0%** (`0/16` questions) | Zero duplicate questions |
| **Creative Domain Jargon-Free Accuracy** | **100.0%** (`3/3` creative categories) | Zero software jargon in `video_editing`, `ui_ux_design`, `digital_marketing` |
| **Auto Category Detection Accuracy** | **83.33%** (`5/6`) | `MC-05` (Instagram/LinkedIn content calendar) mapped to adjacent `content_creation` instead of `digital_marketing` (retained honestly) |
| **Conflict Detection Accuracy** | **83.33%** (`5/6`) | `MC-03` subtle self-reversal (`"NOT have ... friend messaging. Actually please include friend messaging"`) missed by live 4B model (retained honestly) |
| **Mean / Max Processing Latency** | **26,342.4 ms** / **47,408.2 ms** | `5/6` ran live `ollama/gemma3:4b`; `MC-02` transparently triggered `deterministic_fallback` (`4.65s`) and disclosed mode in metadata |

---

## 4. AlignAI Live Benchmark & Multimodal Verification Summary

- **AlignAI V5 6-Pair Live Benchmark (`V5_LIVE_BENCHMARK.json`):** **6 / 6 (100.0%)** passed, **100.0%** exact participant quote grounding (`CSEG/FSEG` bound to `submission_id` & `version`, zero `[:180]` fallback), **100.0%** `complete_coverage` across long submissions (`>2,500` chars), **0** private-note canary leaks (`test_v5_06`).
- **Multimodal Source Input Verification (`backend/tests/test_multimodal_sources.py` + `scripts/e2e_v5_multimodal_browser_test.py`):**
  - WhatsApp Screenshot PNG: RapidOCR ONNX (`avg_conf=0.98`) + live `ollama/gemma3:4b` vision observation (`OCR + Vision Analysed`).
  - Spoken English WAV: Local `faster-whisper` (`tiny`, CPU `int8`) via `PyAV` produced exact `[00:00 - 00:05]` timestamped transcript (`Audio Transcribed (Whisper)`); silent WAV honestly rejected without hallucinating speech; missing consent blocked with HTTP `400`.
  - PDF (`PyMuPDF`, 2-page page-level attribution) & DOCX (`python-docx`, paragraphs + tables): Extracted and attributed cleanly to `SRC-002`/`SRC-003` while keeping `SRC-001` immutable.
  - External URLs (`beautifulsoup4` + `httpx`): Strict SSRF validator blocked `127.0.0.1`, `localhost`, `169.254.169.254`, private LAN IPs, `file://`, `ftp://`, and embedded credentials (`400`), while safely extracting accessible public HTML and honestly reporting HTTP `404` failures.
