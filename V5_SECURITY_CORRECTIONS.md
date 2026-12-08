# BriefReady V5 — Security & Privacy Corrections Report

**Release:** BriefReady V5 (`5.0.0`) · **Branch:** `v5-final-round2`  
**Verification Standard:** Every security claim below is backed by executed automated regression tests in `backend/tests/test_v5_audit_fixes.py`, `backend/tests/test_alignai.py`, `backend/tests/test_collaboration_security.py`, and `backend/tests/test_document_and_edge_cases.py`.

---

## 1. Critical Security & Privacy Fixes Implemented in V5

### 1.1 Elimination of AI Scope Mediator Private-Note Leakage (§4)
- **Root Cause in V4:** `mediate_finding()` passed `viewer_role=member.role` to `run_scope_mediator()`, which invoked `retrieve_project_memory(..., viewer_role="freelancer")` when triggered by a freelancer—pulling `visibility="freelancer_only"` private notes into the mediation evidence pack—and then persisted that payload directly into `AlignmentFinding.mediation_evidence_json` (a shared database column returned to customers).
- **V5 Fix (`alignai_agent.py`, `alignai_router.py`):**
  1. Shared mediation (`private_only=False`, default) ALWAYS sets `visibility_scope="shared"` and passes `viewer_role="customer"` to `retrieve_project_memory()`, strictly filtering `ProjectEmbedding.visibility == "shared"` at the database query layer AND applying a second defense-in-depth post-filter (`h.get("visibility") == "shared"`).
  2. Optional private freelancer mediation (`private_only=True`) requires `member.role == "freelancer"` (returns `403 Forbidden` for customers), tags output with `visibility="freelancer_only"`, and is **NEVER** persisted to `AlignmentFinding.mediation_evidence_json`.
  3. Serializer guard `_serialize_finding()` explicitly strips any mediation payload with `visibility == "freelancer_only"`.
- **Executed Proof (`test_v5_06_mediator_zero_private_note_leakage_regression`):** Stored unique confidential canary string `"CONFIDENTIAL_FREELANCER_MARGIN_9981_XRAY_NEVER_EXPOSE"` in a freelancer-only private note, executed shared mediation AND private mediation as the freelancer, and verified the canary string is 100% absent from every customer-accessible endpoint (`GET /alignai`, `GET /projects/{id}`, `GET /comments`, `GET /sources`, `GET /notifications`) and that `private_only=true` returns `403` to customers.

### 1.2 Idempotent Resolution Approval & Concurrency Protection (§5)
- **Root Cause in V4:** Repeated calls to `POST /api/projects/{id}/alignai/resolutions/{res_id}/approve` re-executed brief creation, Markdown appending, notifications, and memory indexing.
- **V5 Fix (`alignai_router.py`, migration `e5f9b032c8d3`):**
  - Added `applied_at` column and row-level locking (`with_for_update()` on PostgreSQL, atomic DB transaction on SQLite).
  - Replaying an already mutually approved resolution returns HTTP `200` with `already_applied: true, idempotent_replay: true` and performs **zero** database mutations.
  - Competing pending resolutions on the same finding are atomically marked `superseded` on first mutual approval; attempting to approve rejected, superseded, or competing resolutions returns HTTP `409 Conflict`.
- **Executed Proof (`test_v5_07_resolution_approval_idempotent_replay_and_conflict_guards`):** Replayed approval 3 times across both roles and asserted exact unchanged row counts for `BriefVersion`, `Notification`, `ProjectEmbedding`, and `markdown_text`, plus `409 Conflict` on competing resolution.

### 1.3 Stale Perspective Version Protection (§6)
- **V5 Fix:** Bound every `AlignmentRun` to `(customer_submission_version, freelancer_submission_version)` and `is_stale`. Submitting a newer perspective marks prior runs `is_stale=True`, supersedes pending resolutions on stale runs, prevents obsolete resolutions from mutating current scope (`409 Conflict`), and preserves full historical audit records.
- **Executed Proof (`test_v5_08_stale_perspective_versions_and_historical_preservation`).**

### 1.4 Production Secret & Email OTP Enforcement (§14 & §15)
- **Production Secret Guard (`main.py`):** `validate_production_secrets()` runs at FastAPI lifespan startup and raises `RuntimeError` if `APP_ENV=production` is paired with any `dev-only-*` or `< 32`-byte `SECRET_KEY`.
- **Mandatory Production OTP Guard (`invitations_router.py`):** When `APP_ENV=production` with SMTP configured (or `REQUIRE_EMAIL_OTP=true`), `accept_invitation()` refuses unverified acceptance without a valid 6-digit OTP (`403 Forbidden`), eliminating silent email-ownership bypass.
- **Honest Email Delivery Disclosure:** Outbound SMTP credentials (`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`) are not provisioned in this local machine environment, so live external SMTP delivery was not executed locally (the SMTP client, HMAC-SHA256 OTP hashing, 10-minute expiry, 5-attempt lockout, and production enforcement are fully verified).
- **Executed Proof (`test_v5_12_security_production_secret_and_otp_bypass_guard`).**

---

## 2. Full Security Verification Matrix

| Control | Test Executed | Result |
|---|---|---|
| Cross-project access isolation (403) | `test_alignai_13_cross_project_access_isolation`, `test_full_freelancer_customer_collaboration_and_security` | **PASS** |
| Private-note RAG & endpoint isolation | `test_rag_zero_cross_project_leakage_and_visibility_isolation`, `test_v5_06` | **PASS** |
| Shared mediator zero private leakage | `test_v5_06_mediator_zero_private_note_leakage_regression` | **PASS** |
| Session revocation & expiry | `test_expired_session_rejected` | **PASS** |
| Invitation token expiry, replay & revocation | `test_full_freelancer_customer_collaboration_and_security`, `test_invitation_otp_challenge_and_ready_endpoints` | **PASS** |
| OTP validation & production bypass block | `test_invitation_otp_challenge_and_ready_endpoints`, `test_v5_12` | **PASS** |
| Approval replay & concurrent conflict block | `test_v5_07_resolution_approval_idempotent_replay_and_conflict_guards` | **PASS** |
| Stale perspective invalidation | `test_v5_08_stale_perspective_versions_and_historical_preservation` | **PASS** |
| Immutable approved briefs (SHA-256) | `test_alignai_09_11_12`, `test_v5_09` | **PASS** |
| Prompt injection defense | `test_prompt_injection_resistance`, `V3-24` live benchmark | **PASS** |
| Malicious/oversized input & upload guards | `test_empty_request_rejected`, `test_health_ready_and_long_request_limit` | **PASS** |
| Production secret startup enforcement | `test_v5_12_security_production_secret_and_otp_bypass_guard` | **PASS** |
