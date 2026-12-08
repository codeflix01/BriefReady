# BriefReady V6 — Authoritative AI Accuracy Evaluation Report

**Release:** BriefReady V6 (`6.0.0`) · **Historical Snapshots:** Preserved separately in `docs/evaluation/HISTORICAL_INDEX.md`.  
**Model & Training Disclosure:** BriefReady V6 uses **pretrained** open-source neural models (`BAAI/bge-small-en-v1.5`, `cross-encoder/nli-deberta-v3-xsmall`, `rapidocr-onnxruntime`, `faster-whisper-tiny`) combined with live LLM inference (`ollama/gemma3:4b` local GPU default; `gemini-2.5-flash` free-tier ready). **No custom model training, weight fine-tuning, or universal 100% NLP accuracy is claimed.** Live LLM metrics and Deterministic + ONNX Neural fallback metrics are reported strictly separately. Held-out labels were never modified.

---

## 1. Held-Out 50-Case Benchmark (`V5_LIVE_BENCHMARK.json` — Unchanged Labels)

Evaluated across **50 held-out cases** (`V3-01..30`, `V4-31..40`, and `10` independent unseen `V5-41..50`) using the preserved V5/V6 AI orchestration engine:

| Metric | Live LLM (`ollama/gemma3:4b` + ONNX) — All 50 Cases | Live LLM (`ollama/gemma3:4b`) — 10 Unseen Cases | Deterministic + ONNX Neural Fallback — All 50 Cases |
|---|---:|---:|---:|
| **Confirmed Requirement Precision** | **100.0%** | **100.0%** | **100.0%** |
| **Unsupported Confirmation Rate** | **0.0%** (`0` items) | **0.0%** (`0` items) | **0.0%** (`0` items) |
| **Confirmed Requirement Recall** | **92.33%** | **96.67%** | **85.67%** |
| **Confirmed F1 Score** | **93.73%** | **98.00%** | **89.88%** |
| **Exact Source Quote Validity** | **100.0%** | **100.0%** | **100.0%** |
| **Unclear / Ambiguity Recall** | **95.0%** | **95.0%** | **100.0%** |
| **Exclusion Respect (Negative Constraints)** | **100.0%** | **100.0%** | **100.0%** |
| **Contradiction Detection Accuracy** | **96.0%** (`97.5%` on 40 V4) | **90.0%** | **100.0%** |
| **Clean Questions (0 Exclusion Leaks)** | **100.0%** | **100.0%** | **100.0%** |
| **Critic Verification Complete** | **100.0%** | **100.0%** | **100.0%** |
| **Strict 100%-Recall Pass / V4-Compat Pass** | **80.0%** / **90.0%** | **80.0%** / **90.0%** | **68.0%** / **94.0%** |
| **Mean Processing Latency** | **36,280.9 ms** (`36.3s`) | **74,439.6 ms** | **396.5 ms** (`0.4s`) |

---

## 2. Live 6-Category Compliance Audit (`docs/evaluation/v5_final_compliance_metrics.json`)

Executed live on `ollama/gemma3:4b` + ONNX BGE + ONNX DeBERTa-v3 across 6 non-demo categories (`video_editing`, `website_development`, `mobile_app_development`, `ui_ux_design`, `digital_marketing`, `ai_ml_projects`):
- **Schema Validation (`AnalysisResultOut`):** **100.0%** (`6/6`)
- **Exact Source Quote Validity:** **100.0%** (`37/37`)
- **Unsupported Confirmation Rate:** **0.0%** (`0/37`)
- **Duplicate Question Rate (Jaccard ≥ 0.72):** **0.0%** (`0/16`)
- **Creative Domain Jargon-Free Accuracy:** **100.0%** (`3/3`)
- **Category Auto-Detection Accuracy:** **83.33%** (`5/6` — `MC-05` Instagram/LinkedIn calendar mapped to adjacent `content_creation`, retained honestly)
- **Contradiction Detection Accuracy:** **83.33%** (`5/6` — `MC-03` subtle self-reversal missed by local 4B model, retained honestly)
- **Mean / Max Latency:** **26,342.4 ms** / **47,408.2 ms** (`5/6` live `ollama/gemma3:4b`, `MC-02` transparently disclosed `deterministic_fallback` at `4.65s`)

---

## 3. AlignAI & Multimodal Extraction Verification

- **AlignAI 6-Pair Live Benchmark (`V5_LIVE_BENCHMARK.json`):** **6 / 6 (100.0%)** passed, **100.0%** exact `CSEG/FSEG` participant quote grounding, **100.0%** `complete_coverage` on long submissions, **0** private-note canary leaks (`test_v5_06`).
- **Multimodal Pipelines (`test_multimodal_sources.py` — 9/9 + Live Chrome E2E):**
  - **WhatsApp Screenshot PNG:** RapidOCR ONNX (`avg_conf=0.98`) + live `ollama/gemma3:4b` vision (`OCR + Vision Analysed`).
  - **Spoken English WAV:** Local `faster-whisper` (`tiny`, CPU `int8`) via `PyAV` produced exact `[00:00 - 00:05]` timestamped transcript (`Audio Transcribed (Whisper)`); silent audio honestly rejected; missing consent blocked (`400`).
  - **PDF (2-page) & DOCX (tables):** Exact text & page attribution (`SRC-002`/`SRC-003`) while `SRC-001` stays immutable.
  - **Website URLs:** SSRF validator blocked private/loopback/metadata/non-HTTP URLs (`400`); accessible HTML extracted cleanly; HTTP `404` failed honestly.
