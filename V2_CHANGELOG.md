# BriefReady V2 — Upgrade Changelog (`master` → `v2-upgrade`)

Every item below represents verified source-code changes built on top of the stable V1 baseline without removing any working V1 functionality.

## 1. Real Pretrained Neural AI Upgrades
- **Pretrained Neural Semantic Embeddings (`backend/app/ai/models/neural_models.py`):** Replaced V1 128-dim feature hashing with real pretrained 384-dim `BAAI/bge-small-en-v1.5` (quantized ONNX via `onnxruntime` + `tokenizers`), with batch embedding generation, L2 normalization, LRU caching, and dimension-safe `hashed-fallback-384` only when offline.
- **Hybrid BM25 + Neural RRF RAG (`backend/app/ai/retrieval/rag_engine.py`):** Upgraded Layer 1 (11-category KB, cached embeddings) and Layer 2 (project-scoped memory) to genuine Okapi BM25 (`rank-bm25`) + 384-dim neural vector similarity combined via Reciprocal Rank Fusion (`k=60`), plus native PostgreSQL `pgvector` `<=>` cosine distance SQL query path and `reindex_project_embeddings()`.
- **Authorized Project Memory Wiring (`extraction_agent.py`, `orchestrator.py`):** Fixed V1 Audit Weakness #3 — authorized Layer-2 project memory records are now injected directly into extraction prompts with context budgeting, deduplication, and prompt-injection sanitization.
- **Pretrained Neural NLI Verification (`evidencetrace_agent.py`):** Upgraded EvidenceTrace to a 6-stage verification pipeline integrating real pretrained `cross-encoder/nli-deberta-v3-xsmall` (ONNX) with calibrated entailment/contradiction/neutral thresholds alongside exact substring/offset checks and negation polarity guards.
- **Real Multimodal OCR (`document_agent.py`):** Integrated `rapidocr-onnxruntime` (PaddleOCR v4 ONNX) extracting real text, confidence scores, and bounding boxes from PNG/JPG screenshots AND scanned image-only PDF pages rendered via PyMuPDF.
- **Documented Adaption AI Client (`backend/app/ai/adaption_client.py`, `scripts/adaption_sync.py`):** Implemented official REST client targeting `https://api.prod.adaptionlabs.ai/api/v1/datasets` (`Bearer ptlive_*`), exposing live readiness at `GET /api/adaption/status` without fabricating remote runs when credentials are absent.
- **Plain-Language Execution Progress (`project_service.py`):** Added task-derived human-readable `progress_summary` sentences (e.g. completed vs. in-progress vs. blocked deliverables) shown in the Customer Portal.

## 2. Security, Schema & Deployment Readiness
- **Email OTP Ownership Verification (`invitations_router.py`):** Added `POST /api/invitations/{token}/request-otp` issuing cryptographically random 6-digit OTPs stored strictly as HMAC-SHA256 hashes (10-min TTL, max 5 attempts, optional SMTP dispatch) and returning transparent `email_ownership_verified` status on acceptance.
- **Alembic V2 Migration (`57147f09dd09_v2_neural_embeddings_otp_metadata.py`):** Added `embedding_model`, `embedding_dim`, `processing_mode`, `nli_model`, `otp_hash`, `otp_expires_at`, `otp_attempts`, and `email_verified`.
- **Windows Launcher & Cloud Templates:** Added `START_BRIEFREADY.ps1`, `frontend/vercel.json`, and `render.yaml`; tightened `.gitignore` and archive scripts to exclude `*.db-wal` and `*.db-shm`.

## 3. Complete Editorial Modernism UI/UX Redesign
- **New Brand System (`index.html`, `index.css`, `GeometricArt.tsx`):** Warm cream canvas (`#F8F7F2`), primary ink (`#171717`), electric blue (`#4565EF`), tangerine orange (`#FF793E`), fresh green (`#5AC484`), sunshine yellow (`#FFC83D`), soft lilac (`#C287D8`), Space Grotesk + DM Sans typography, and custom geometric SVG brand mark & hero composition.
- **Redesigned Landing Page, Instant Review Studio, Freelancer Dashboard & Customer Portal:** Added Copy Original button, lilac Explicit Exclusions section, neural model / processing mode transparency ribbon, plain-language customer navigation & progress summaries, lazy-loaded routes (`React.lazy` + `Suspense`), and `prefers-reduced-motion` accessibility support.

## 4. Expanded 320-Case Evaluation & Live Comparative Benchmark
- Expanded dataset from 105 to **320 reviewed cases** (`80` dev + `240` held-out, including Hinglish code-mixed requests and school anti-hallucination tests).
- Executed genuine 3-system benchmark (`scripts/benchmark_v2_comparative.py`): System A (Live Ollama `qwen2.5:3b` unverified) vs. System B (V1 heuristic) vs. System C (V2 Neural BGE + BM25/RRF + DeBERTa-v3 NLI) + System C-Live + 24 adversarial Neural NLI traps.
