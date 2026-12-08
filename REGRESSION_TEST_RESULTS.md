# BriefReady V3 — Regression Test Results

**Date:** 2026-12-07  
**Branch:** `v3-dynamic-intelligence`

All previously working V1 and V2 capabilities were re-verified after the V3 dynamic intelligence upgrade:

| Regression Suite | Tests | Result | Notes |
|---|---|---|---|
| `tests/test_ai_intelligence.py` | 7 / 7 | **PASS** | Mandatory cafe scenario, negation safety, EvidenceTrace fake-quote & negation-inversion blocking, timeline conflict, category differentiation, prompt injection defense, clarification readiness increase |
| `tests/test_collaboration_security.py` | 3 / 3 | **PASS** | Guest Workflow A without login, empty request rejection, full freelancer-customer lifecycle, Argon2id auth, single-use hashed invitations, dual approval, immutable brief versions, scope change intelligence, private note isolation |
| `tests/test_document_and_edge_cases.py` | 4 / 4 | **PASS** | PDF/DOCX/TXT extraction, zero cross-project RAG leakage, expired session rejection, `/api/health`, `/api/ready`, 25k-char guard |
| `tests/test_v2_neural_and_security.py` | 6 / 6 | **PASS** | Pretrained `BAAI/bge-small-en-v1.5` ONNX semantic similarity, Hybrid BM25 + Neural RRF, pretrained `cross-encoder/nli-deberta-v3-xsmall` ONNX contradiction blocking, real RapidOCR on PNG & scanned PDF, neural telemetry, 6-digit HMAC Email OTP challenge |
| `tests/test_dynamic_intelligence.py` | 14 / 14 | **PASS** | All 13 V3 dynamic/anti-hardcoding scenarios + metamorphic flip invariants |
| Frontend `tsc --noEmit && vite build` | 0 errors | **PASS** | Clean production bundle across all lazy-loaded routes |
| Frontend Vitest (`LandingReview.test.tsx`) | 3 / 3 | **PASS** | Guest instant review, editable example, verified EvidenceTrace rendering |
| Two-Browser Playwright E2E (`e2e_two_browser_test.py`) | 13 / 13 steps | **PASS** | Full Context A (Freelancer) + Context B (Customer) end-to-end persistence & 9 fresh V3 screenshots |
| Alembic Schema Migration | 3 / 3 revisions | **PASS** | Clean `initial_schema -> v2_neural_embeddings_otp_metadata -> v3_dynamic_intelligence_fields` |
