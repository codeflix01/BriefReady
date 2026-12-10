# BriefReady V9 — 35-Point Production Security Audit Report

**Audit Date:** 2026-12-10  
**Target Version:** BriefReady V9 (`version: 9.0.0`, without creating a new version or renaming the product)  
**Target Architecture:** React + Vite + Tailwind (`https://briefready-flax.vercel.app`) ↔ FastAPI (`https://briefready-api-2hy9.onrender.com`) + Neon PostgreSQL (`h8c2e365f1a6`) + Isolated Browser Worker (`browser-worker/app.py`)  
**Regression Verification Summary (Local Post-Corrections Run — Production Redeploy Intentionally Held Pending Explicit Authorization):**  
- **Backend Pytest:** **`108 / 108 PASSED`** (`111.47s`, clean isolated SQLite DB: `96` core/V9 tests + `7` security audit regression tests + `5` targeted V9 correction regression tests in `backend/tests/test_v9_final_corrections.py`)  
- **Frontend Audit & Build:** `npm audit --omit=dev` **`0 vulnerabilities`** (`57` prod deps clean; `3` dev-only `vitest`/`@vitest/mocker`/`tinypool` advisories requiring breaking `vitest@5.1.2` bump — not shipped to production), `tsc --noEmit` (`0` errors), Vitest **`7 / 7 PASSED`** (`4` Round-3 failure/security tests + `3` landing tests), `vite build` clean (`0` source maps in `dist/`)  
- **Secret Scan (`git grep`):** Clean (only synthetic test literals inside `backend/tests/test_v9_security_audit_35pt.py:105,114`, zero real API keys or DB passwords in source)  
- **Note on Scanners:** `pip-audit`, `bandit`, `semgrep`, and `safety` are NOT installed in `.venv` or globally (`NOT_INSTALLED`); reported honestly rather than fabricating a clean Python CVE scan. Manual static audit + `git grep` secret/sink scans + Python/FastAPI exploit regression tests were executed.

> **Engineering Honesty Notice:** No software can be guaranteed 100% vulnerability-free. Controls where infrastructure constraints or architectural trade-offs leave residual risk (`#9`, `#11`, `#14`, `#17`, `#20`, `#24`) are marked **`PARTIAL`** or **`NOT APPLICABLE`** honestly below.

---

## Summary Matrix (35 Controls)

- **`PASS`:** **30 Controls** (`#1–#8, #10, #12–#16, #18, #19, #21–#23, #25–#35`)
- **`PARTIAL`:** **4 Controls** (`#9` single-factor user login without TOTP; `#11` ORM isolation + `set_config('app.current_user_id')` + non-owner RLS SQL migration `backend/scripts/postgres_rls_setup.sql` ready, pending staging verification on non-owner Neon role; `#20` zero prod npm advisories / dev-only `vitest` advisories & `pip-audit` not installed; `#24` hardened Playwright worker code `PASS` locally, live external host above Render 512 MB cap not yet deployed)
- **`NOT APPLICABLE`:** **1 Control** (`#17` external third-party webhook ingestion — no webhook endpoints exist; internal worker uses `hmac.compare_digest` & invites enforce single-use replay defense)
- **`FAIL` / Critical Unresolved:** **0 Controls**

---

## SECTION A — WEB APPLICATION SECURITY (Controls #1 – #20)

### Control #1 — SQL Injection Prevention (`SQLAlchemy` Parameterized Queries)
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/database.py:41-57`, `backend/app/routers/*.py`, `backend/app/routers/auth_router.py:104-110`
- **Technical Explanation:** All ORM queries across routers and AI engines use SQLAlchemy 2.x parameterized bindings (`Session.query(...).filter(...)`). Zero raw string-interpolated `text(f"SELECT ...")` user queries exist in routers (`PRAGMA table_info({tbl})` in `database.py:108` iterates solely over an internal static tuple on SQLite dev init).
- **Potential Impact:** Database exfiltration or auth bypass if concatenated SQL were constructed from request parameters.
- **Reproduction:** Submitted `email: "admin' OR '1'='1' --@example.com"` to `POST /api/auth/login`.
- **Implemented Correction:** Verified zero dynamic SQL concatenation across backend.
- **Regression Test & Retest:** `test_sec_01_sqli_headers_cors_argon2id_and_secret_redaction` → **`PASSED`** (`401`/`422` safely, no SQL syntax errors).
- **Remaining Limitations:** None observed in application ORM code.

### Control #2 — XSS Prevention, Unsafe HTML Rendering & Security Headers
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `frontend/src/**/*.tsx`, `backend/app/main.py:146-156`
- **Technical Explanation:** Static grep scan across all `frontend/src/**/*.tsx` and `.ts` files found **0** usages of `dangerouslySetInnerHTML`, `innerHTML`, `document.write`, or `eval(`. React JSX auto-escapes rendered text/Markdown views. Backend `security_controls_middleware` adds `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and `Strict-Transport-Security` (in production).
- **Potential Impact:** Stored XSS via crafted project requests, briefs, comments, or extracted document text.
- **Reproduction:** Checked `frontend/src` for raw HTML sinks and inspected response headers on `/api/health`.
- **Implemented Correction:** Added defensive HTTP response headers in `backend/app/main.py:146-156`.
- **Regression Test & Retest:** `test_sec_01_sqli_headers_cors_argon2id_and_secret_redaction` + static scan → **`PASSED`**.
- **Remaining Limitations:** Full browser CSP header can optionally be added on Vercel `vercel.json` later if inline scripts are restricted.

### Control #3 — CSRF Protection Appropriate to Architecture
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/main.py:102-128`, `backend/app/routers/auth_router.py:81-91`
- **Technical Explanation:** Cross-site cookie requests using `SameSite=None; Secure` (`briefready_session`) previously lacked server-side `Origin`/`Referer` verification when no `Authorization: Bearer` header was present.
- **Potential Impact:** Cross-site forged `PATCH`/`POST`/`DELETE` mutations from third-party sites if cookie-authenticated without Bearer header.
- **Reproduction:** Sent `PATCH /api/auth/me` with valid `briefready_session` cookie and `Origin: https://attacker-csrf.invalid` (or missing `Origin`) → before fix, accepted `200 OK`; after fix, blocked **`403 Forbidden`**.
- **Implemented Correction:** Added middleware enforcement in `backend/app/main.py:102-128` verifying every cookie-only state-changing request matches allowlisted `cors_origin_list` (or `dev_cors_origin_regex` in non-prod), while preserving credential/guest/invite-token endpoints and natural-CSRF-safe Bearer-header requests.
- **Regression Test & Retest:** `test_sec_03_csrf_blocks_untrusted_origin_on_cookie_auth_and_allows_trusted` → **`PASSED`** (`403` on untrusted/missing origin, `200` on allowlisted origin).
- **Remaining Limitations:** Dedicated anti-CSRF double-submit token would be needed only if cross-origin GET mutations were ever introduced (none exist).

### Control #4 — Server-Side File MIME, Magic-Byte, Size & Content Validation
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/security/auth.py:327-411`, `backend/app/routers/analyse_router.py:99`, `backend/app/routers/projects_router.py:449`, `backend/app/routers/doneproof_router.py:600`
- **Technical Explanation:** Previously `validate_upload()` checked only extension and byte length, trusting client extensions/MIME headers (e.g., HTML renamed to `.png` or executable renamed to `.pdf`).
- **Potential Impact:** Malicious binary/HTML disguised uploads, parser crashes, or oversized memory allocation.
- **Reproduction:** Uploaded `<script>alert(1)</script>` named `xss.png` to `/api/analyse/extract-source` and called `validate_upload()` with `MZ...` named `invoice.pdf` and `\x00` bytes in `notes.txt`.
- **Implemented Correction:** Implemented `_validate_magic_bytes()` in `backend/app/security/auth.py:327-411` inspecting real binary headers (`\x89PNG`, `\xff\xd8\xff`, `RIFF..WEBP`, `%PDF-`, `PK\x03\x04` DOCX, `RIFF..WAVE`, `ID3`/MPEG frame, `ftyp`, `OggS`, `\x1a\x45\xdf\xa3`, null-byte rejection for `.txt/.md`) and passed `raw_bytes` from all 3 upload endpoints.
- **Regression Test & Retest:** `test_sec_04_file_magic_bytes_zip_bomb_and_zip_slip_blocked` → **`PASSED`** (`400 Bad Request` across all disguised inputs).
- **Remaining Limitations:** Polyglot files combining valid magic bytes with trailing payloads cannot be completely excluded by magic-byte checks alone; downstream PyMuPDF/Pillow/python-docx run read-only text/pixel extraction only.

### Control #5 — SSRF Prevention Across All Outbound HTTP Requests
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/security/network_guard.py`, `backend/app/security/auth.py:424-497`, `backend/app/ai/agents/document_agent.py`, `backend/app/ai/agents/doneproof_engine.py`, `browser-worker/app.py`
- **Technical Explanation:** `validate_external_http_url()` + `resolve_and_pin_public_ip()` reject private, loopback, link-local, multicast, unspecified, metadata (`169.254.169.254`), octal (`0177.0.0.1`), hex (`0x7f000001`), decimal integer (`2130706433`), IPv6-mapped IPv4 (`::ffff:127.0.0.1`), and credentialed URLs before outbound connection. Eliminated DNS-rebinding TOCTOU in `httpx` via `PinnedPublicSyncBackend` / `PinnedPublicAsyncBackend` (overriding `httpcore.connect_tcp()` to dial strictly the validated IP while preserving TLS SNI), and in `browser-worker/app.py` via `_pinned_host_resolver_rule()` (`--host-resolver-rules=MAP <host> <pinned_public_ip>`).
- **Potential Impact:** Cloud metadata theft, localhost admin access, or DNS-rebinding bypass against internal services.
- **Reproduction:** Tested `test_corr_04_pre_connection_ssrf_blocks_dns_rebinding_targets`, `test_sec_05`, `test_v9_03`, and live TLS SNI request (`create_pinned_sync_client().get('https://example.com')` -> `HTTP 200`).
- **Implemented Correction:** Created `backend/app/security/network_guard.py` and wired `create_pinned_sync_client()` / `create_pinned_async_client()` + Chromium `--host-resolver-rules` pinning.
- **Regression Test & Retest:** `test_corr_04_pre_connection_ssrf_blocks_dns_rebinding_targets` + `test_sec_05` + `test_v9_03` + HTTPS SNI smoke test → **`PASSED`**.
- **Remaining Limitations:** Bounded redirects (`<= 4` hops) remain re-validated hop-by-hop; custom allowlist mode applies only when `allow_localhost_test=True` in local tests.

### Control #6 — BOLA / IDOR Protection Across Every Project-Scoped Endpoint
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/security/auth.py:211-235`, `backend/app/routers/{projects,briefs,execution,alignai,briefdna,simulator,doneproof,invitations}_router.py`
- **Technical Explanation:** Every project-scoped route calls `require_project_membership(db, project_id, current_user)` validating both existence (`404`) and explicit `ProjectMember` row (`403`).
- **Potential Impact:** Unauthorized read/write access to victim projects, briefs, simulations, or verification data.
- **Reproduction:** Registered outsider `o_h` and invoked `GET` on `/projects/{pid}`, `/briefdna`, `/simulations`, `/doneproof`, `/alignai`, `/tasks`.
- **Implemented Correction:** Verified enforcement across every router (`tests/test_v9_security_audit_35pt.py` + `tests/test_collaboration_security.py`).
- **Regression Test & Retest:** `test_sec_06_bola_idor_expectation_privacy_graphrag_isolation_and_concurrent_approval` → **`PASSED`** (`403` on all 6 endpoints).
- **Remaining Limitations:** None identified.

### Control #7 — IP-Based & User-Based Rate Limiting (Including Expensive AI Endpoints)
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/main.py:79-81,130-142`, `backend/app/security/auth.py:276-291`, `backend/app/config.py:38`, `backend/app/routers/{analyse,auth,invitations}_router.py`
- **Technical Explanation:** Auth/guest routes previously rate-limited per IP, while authenticated expensive project AI endpoints (`/briefdna/query`, `/simulations`, `/doneproof/verify`, `/alignai/*`, `/analyse`, `/assistant`, `/execution-plan/generate`, `/sources`) lacked uniform IP + user rate limits.
- **Potential Impact:** API exhaustion / AI token abuse via authenticated loops or distributed single-account calls.
- **Reproduction:** Issued 7 rapid `POST /api/projects/{pid}/briefdna/query` requests with `AI_RATE_LIMIT_PER_MINUTE=5`.
- **Implemented Correction:** Added proxy-aware `get_client_ip()` + dual `ai_ip:{ip}` and `ai_user:{sub}` sliding-window rate limiting across all expensive project AI/multimodal/verification POST paths (`main.py:130-142`).
- **Regression Test & Retest:** `test_sec_07_expensive_ai_endpoint_rate_limiting_returns_429` → **`PASSED`** (`429` enforced after ceiling).
- **Remaining Limitations:** `SlidingWindowRateLimiter` is process-local in-memory (`workers=1` on Render); multi-worker horizontal scaling would require Redis-backed rate limiting.

### Control #8 — Secure Argon2id Password Hashing
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/security/auth.py:20,30-42`
- **Technical Explanation:** Uses `argon2-cffi==25.1.0` `PasswordHasher(time_cost=2, memory_cost=65536, parallelism=2)` producing `$argon2id$` hashes with per-password random salts and safe `VerifyMismatchError` catching.
- **Potential Impact:** Offline brute-force password recovery if DB leaked.
- **Reproduction:** Hashed sample password and verified hash prefix & wrong-password rejection.
- **Implemented Correction:** Already enforced; verified directly.
- **Regression Test & Retest:** `test_sec_01_sqli_headers_cors_argon2id_and_secret_redaction` → **`PASSED`**.
- **Remaining Limitations:** None identified.

### Control #9 — MFA for Privileged Accounts
- **Status:** **`PARTIAL`** *(No admin/superuser accounts exist; invitations optionally enforce 6-digit email OTP when SMTP is configured)* | **Severity:** Medium
- **Affected Files:** `backend/app/routers/auth_router.py`, `backend/app/routers/invitations_router.py:285-370`
- **Technical Explanation:** Platform roles are strictly project-scoped (`freelancer`, `customer`) with no global admin/staff backoffice. Customer invitation acceptance enforces 6-digit SHA-256 OTP when SMTP is configured (`smtp_live`), whereas user password login is single-factor (`email + password`) because TOTP/WebAuthn is not implemented.
- **Potential Impact:** Account compromise if a freelancer/customer reuses a leaked password.
- **Reproduction:** Inspected `auth_router.py` (no TOTP endpoints).
- **Implemented Correction:** Verified invite OTP enforcement in production SMTP mode; kept password login smooth per UX baseline.
- **Regression Test & Retest:** `test_public_collaboration_links.py::test_production_never_exposes_dev_otp_and_enforces_smtp_otp_and_samesite_none` → **`PASSED`**.
- **Remaining Limitations:** No TOTP/WebAuthn 2FA for user login; production Render currently has `smtp_not_configured`.

### Control #10 — Backend-Enforced Role-Based Access Control (RBAC)
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/security/auth.py:211-235`, `backend/app/routers/execution_router.py:286,327,658`, `backend/app/routers/doneproof_router.py:675,795-835`
- **Technical Explanation:** Strict server-side role separation verified: only `freelancer` project members can create/update/delete tasks, delete delivery evidence, generate execution plans, or review scope changes; only mutual two-role action can approve briefs, criteria, and contractual failure waivers; freelancers cannot unilaterally accept unverified/partial delivery checks.
- **Potential Impact:** Horizontal or vertical privilege escalation (`customer` creating freelancer tasks or `freelancer` self-approving delivery).
- **Reproduction:** Attempted `POST /api/projects/{pid}/tasks` using customer credentials and unilateral delivery acceptance as freelancer.
- **Implemented Correction:** Reinforced mutual waiver & acceptance role checks in V9 (`doneproof_router.py`).
- **Regression Test & Retest:** `test_sec_06` + `test_v9_01_doneproof_blocks_no_run_stale_run_partially_verified_and_unilateral_waiver` → **`PASSED` (`403`/`409`)**.
- **Remaining Limitations:** None identified.

### Control #11 — PostgreSQL Row Level Security (RLS) & Tenant Isolation
- **Status:** **`PARTIAL`** *(Application ORM isolation `PASS`; PostgreSQL session tenant context + `backend/scripts/postgres_rls_setup.sql` ready; awaiting staging verification with non-owner DB role)* | **Severity:** High
- **Affected Files:** `backend/app/database.py`, `backend/app/security/auth.py`, `backend/scripts/postgres_rls_setup.sql`
- **Technical Explanation:** Added `set_pg_tenant_context(db, user_id)` in `backend/app/database.py` (invoked from `get_optional_user()` in `auth.py`) running `SELECT set_config('app.current_user_id', :uid, true)` inside PostgreSQL transactions, paired with `backend/scripts/postgres_rls_setup.sql` defining a non-owner `briefready_app_user` (`NOBYPASSRLS`) and `FORCE ROW LEVEL SECURITY` policies across 14 project-scoped tables. Per project rules, production Neon permissions are NOT altered without explicit staging verification and authorization.
- **Potential Impact:** Defense-in-depth exposure only if future code omitted `require_project_membership()` while still connected as table owner.
- **Reproduction:** Verified ORM isolation (`test_sec_06`) and Postgres helper integration; native Postgres RLS execution awaits staging non-owner role test.
- **Implemented Correction:** Authored `set_pg_tenant_context()` + `backend/scripts/postgres_rls_setup.sql` defining complete `SELECT`/`INSERT`/`UPDATE`/`DELETE` policies across all 14 RLS-enabled tables (`projects`, `project_members`, `source_documents`, `requirements`, `brief_versions`, `perspective_submissions`, `graph_nodes`, `graph_edges`, `scope_simulations`, `acceptance_criteria`, `delivery_evidence`, `verification_runs`, `acceptance_waivers`, `project_acceptances`) for staging cutover.
- **Regression Test & Retest:** Application tenant isolation verified in `test_sec_06` (`403` across all outsider checks) → **ORM & Session Helper `PASS`, Staging Non-Owner RLS Execution `PENDING`**.
- **Remaining Limitations:** Must execute `backend/scripts/postgres_rls_setup.sql` first on a staging database branch with a restricted `DATABASE_URL` user before cutting over production.

### Control #12 — Cryptographically Strong JWT Secrets, Expiration & Rotation Strategy
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/security/auth.py:60-87,157-170`, `backend/app/config.py:31-33`
- **Technical Explanation:** Uses HS256 JWTs with `sub`, `role`, random 24-byte `jti`, `iat`, `exp` (24h TTL) PLUS server-side `UserSession` SHA-256 HMAC token-hash tracking supporting instant revocation on logout and zero-downtime key rotation via `JWT_PREVIOUS_SECRETS`.
- **Potential Impact:** Forged tokens or inability to rotate compromised keys without logging out all users.
- **Reproduction:** Signed JWT with wrong secret (`test_sec_02`) -> rejected `401`.
- **Implemented Correction:** Added `jwt_previous_secrets` config and `_decode_jwt_with_rotation()` in `auth.py:157-170`.
- **Regression Test & Retest:** `test_sec_02_production_default_secret_rejected_and_jwt_tamper_and_rotation` → **`PASSED`**.
- **Remaining Limitations:** Requires configuring `JWT_PREVIOUS_SECRETS` in Render env during an active secret rotation event.

### Control #13 — Server-Side API Key Isolation & Repository Secret Scanning
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/config.py:39-54`, `frontend/src/**/*`, `.gitignore`, `.env.example`
- **Technical Explanation:** `LLM_API_KEY` (Groq) and `GEMINI_API_KEY` (Google) live strictly in server-side Render env vars; frontend Vercel bundle carries only `VITE_API_BASE_URL`.
- **Potential Impact:** API key theft from browser JS bundle or GitHub history.
- **Reproduction:** Ran `git grep` across repository for `AIza...`, `gsk_...`, `sk-...`, `npg_...` and checked `VITE_*` env usages.
- **Implemented Correction:** Zero secrets in git tree or Vite build; `LLMResult` scrubs accidental error echoes.
- **Regression Test & Retest:** `git grep` secret scan (`git_grep_exit=1`, 0 hits) + public E2E verification → **`PASSED`**.
- **Remaining Limitations:** None identified.

### Control #14 — Secure Authentication Storage Without Exposed Browser-Storage Tokens
- **Status:** **`PASS`** *(Zero persistent Web Storage JWTs; `HttpOnly; SameSite=None; Secure` cookie + ephemeral in-memory tab variable)* | **Severity:** Medium
- **Affected Files:** `frontend/src/services/api.ts`, `frontend/src/context/AuthContext.tsx`, `frontend/src/pages/InviteAcceptPage.tsx`, `frontend/src/tests/Round3Modules.test.tsx`
- **Technical Explanation:** Removed all `localStorage` and `sessionStorage` writes/reads of `briefready_token`. Authentication uses the server-set `HttpOnly; SameSite=None; Secure; Path=/` cookie (`briefready_session`) sent via `credentials: 'include'`, routed same-origin through `frontend/vercel.json` (`/api/:path*` rewrite on `.vercel.app`) so cookies act as first-party cookies even when third-party cookies are blocked, plus a non-persistent JS module variable (`inMemoryTabToken`) for dual-tab Freelancer/Customer sessions.
- **Potential Impact:** Persistent Web Storage token exfiltration is eliminated; an in-memory JS heap token can only exist while an active tab stays open (cleared on reload/tab close, where `AuthContext` falls back automatically to `api.me()` via the `HttpOnly` cookie).
- **Reproduction:** Inspected `frontend/src/` with `git grep` (`briefready_token` occurs only inside comment) and executed `Round3Modules.test.tsx`.
- **Implemented Correction:** Eliminated persistent `localStorage`/`sessionStorage` JWT fallback in `api.ts`, `AuthContext.tsx`, and `InviteAcceptPage.tsx`.
- **Regression Test & Retest:** `Round3Modules.test.tsx::never writes JWT tokens to localStorage or sessionStorage` → **`PASSED`** (`7/7` frontend tests passing).
- **Remaining Limitations:** If third-party cookies are disabled by strict privacy settings in a cross-origin deployment (`vercel.app` ↔ `onrender.com`), a full page reload re-prompts login cleanly unless frontend/backend share an eTLD+1 domain.

### Control #15 — Elimination of Default Production Credentials
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/main.py:39-48`
- **Technical Explanation:** `validate_production_secrets()` aborts startup with `RuntimeError` if `APP_ENV=production` uses empty, `<32`-char, or `dev-only-*` `SECRET_KEY`. Zero default/seeded admin passwords exist in `init_db()` or migrations.
- **Potential Impact:** Universal JWT forgery if dev secret remained in prod.
- **Reproduction:** Executed `validate_production_secrets()` with `APP_ENV=production` and default `SECRET_KEY`.
- **Implemented Correction:** Verified live rejection (`RuntimeError`).
- **Regression Test & Retest:** `test_sec_02` + `test_v5_12_security_production_secret_and_otp_bypass_guard` → **`PASSED`**.
- **Remaining Limitations:** None identified.

### Control #16 — Explicit Production CORS Allowlists
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/config.py:85-111`, `backend/app/main.py:69-77`
- **Technical Explanation:** Wildcard `*` is explicitly stripped (`cleaned != "*"`); `dev_cors_origin_regex` returns `None` when `APP_ENV=production`; production Render accepts ONLY configured Vercel domain(s).
- **Potential Impact:** Arbitrary website credentialed cross-origin reads.
- **Reproduction:** Sent `OPTIONS /api/health` with `Origin: https://evil-attacker.invalid`.
- **Implemented Correction:** Verified `Access-Control-Allow-Origin` is NOT returned for untrusted origins.
- **Regression Test & Retest:** `test_sec_01` + `test_v5_13_cors_preflight_and_registration_local_dev_origins` → **`PASSED`**.
- **Remaining Limitations:** None identified.

### Control #17 — Webhook Signature Verification & Replay Protection
- **Status:** **`NOT APPLICABLE`** | **Severity:** Low
- **Affected Files:** N/A (No inbound third-party webhooks exist; browser-worker uses `hmac.compare_digest` on `X-Worker-Token` in `browser-worker/app.py:59-64`, and invitations enforce single-use consumed status + expiry in `invitations_router.py`)
- **Technical Explanation:** BriefReady does not expose Stripe/GitHub/external webhook endpoints. Wait — invitation acceptance single-use replay protection IS implemented and verified live (`consumed_invite_replay_blocked: true` in E2E).
- **Regression Test & Retest:** `verify_public_deployment.py` + `browser-worker` `401` test (`test_v9_03`) → **`NOT APPLICABLE` (for external webhooks); worker & invite replay `PASS`**.

### Control #18 — Production Source-Map Configuration
- **Status:** **`PASS`** | **Severity:** Low
- **Affected Files:** `frontend/vite.config.ts:8-11`
- **Technical Explanation:** Explicitly configured `build: { sourcemap: false }` in `frontend/vite.config.ts`.
- **Potential Impact:** Full TypeScript source exposure on public CDN.
- **Reproduction:** Built production bundle and checked `dist/` recursively for `*.map`.
- **Implemented Correction:** Added explicit `sourcemap: false` config and verified `0` `.map` files in `dist/`.
- **Regression Test & Retest:** `npm.cmd run build` + `.map` scan → **`PASSED` (`Source maps in dist: 0`)**.
- **Remaining Limitations:** None identified.

### Control #19 — Removal of Credentials, Auth Tokens & Sensitive PII From Logs
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/security/auth.py:111-140,240-260`, `backend/app/ai/providers/llm_provider.py:20-35`
- **Technical Explanation:** Error strings from external providers or audit payloads could echo `gsk_*`, `AIza*`, Bearer JWTs, or DB connection passwords.
- **Potential Impact:** Credential/JWT disclosure in Render/audit logs.
- **Reproduction:** Instantiated `LLMResult` and `redact_secrets()` with synthetic `gsk_`, `AIza`, `Bearer eyJ...`, and `postgresql://user:pass@host` strings.
- **Implemented Correction:** Added `redact_secrets()` recursively scrubbing API keys, tokens, passwords, and JWTs inside both `log_audit()` and `LLMResult.__post_init__()`.
- **Regression Test & Retest:** `test_sec_01` → **`PASSED`**.
- **Remaining Limitations:** Standard uvicorn HTTP access logs still log URL paths (no secrets are ever placed in URL query params for BriefReady APIs).

### Control #20 — Python & JavaScript Dependency Vulnerability Auditing
- **Status:** **`PARTIAL`** | **Severity:** Medium
- **Affected Files:** `frontend/package.json`, `backend/requirements.txt`
- **Technical Explanation:** `npm audit --omit=dev` reported **0 production vulnerabilities**. `npm audit` (including devDependencies) reported **3 advisories** solely in dev test runner `vitest <=4.1.10` (`@vitest/mocker` moderate, `tinypool` critical — requires major breaking upgrade to `vitest@5.1.2`, not shipped to Vercel production bundle). Python `pip` packages checked (`fastapi 0.165.2`, `starlette 1.10.0`, `PyJWT 2.15.1`, `argon2-cffi 25.1.0`, `python-multipart 0.0.34`, `pillow 13.0.0`, `httpx 0.29.0`, `SQLAlchemy 2.1.10` — current releases), though `pip-audit`/`bandit` CLI packages are not installed in `.venv`.
- **Regression Test & Retest:** `npm.cmd audit --omit=dev` (`0 vulnerabilities`) → **Production JS `PASS`, Dev-tool `vitest` + offline `pip-audit` `PARTIAL`**.
- **Remaining Limitations:** Upgrade `vitest` to `5.x` in a dedicated dev-tooling update and run `pip-audit` in CI.

---

## SECTION B — AI & PRODUCT-SPECIFIC SECURITY (Controls #21 – #35)

### Control #21 — Direct & Indirect Prompt Injection Resistance
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/security/auth.py:150-154,295-320`, `backend/app/ai/orchestrator.py:181-186`
- **Technical Explanation:** Untrusted requests, uploaded documents, OCR text, and scraped pages run `detect_prompt_injection()`, trigger explicit warnings, never execute tool calls from text, and require backend exact-quote substring verification + Neural NLI (`entailment` vs `contradiction`) before promoting requirements. Added `wrap_untrusted_content()` with closing-tag neutralization (`</untrusted_source_data>`).
- **Regression Test & Retest:** `test_sec_06` + `test_v8_prompt_injection_source_cannot_approve_brief_or_escalate_permissions` → **`PASSED`**.

### Control #22 — Cross-Project RAG & GraphRAG Data Isolation
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/ai/agents/briefdna_engine.py:725-760`, `backend/app/ai/retrieval/rag_engine.py`, `backend/app/routers/briefdna_router.py:72-122`
- **Technical Explanation:** All vector, BM25, and BriefDNA GraphRAG queries filter strictly on `project_id == project.id` AND `visibility IN allowed_vis` (`["shared"]` for customers; `["shared", "freelancer_only"]` for freelancers) BEFORE scoring or graph traversal. Verified via injecting `INTERNAL_HOURLY_MARGIN_DO_NOT_SHARE_XYZ` as `visibility="freelancer_only"` and querying as customer.
- **Regression Test & Retest:** `test_sec_06` → **`PASSED` (zero leakage)**.

### Control #23 — AI Agent Tool Permissions & Execution Boundaries
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/ai/providers/llm_provider.py`, `backend/app/ai/agents/*.py`
- **Technical Explanation:** AI agents never execute arbitrary shell, SQL, filesystem, or code-eval (`eval`/`exec`) tools; they exchange bounded JSON/text prompts and every DB write/reference is validated server-side against existing DB IDs (`scope_simulator_engine.py:559-614`) and authorized membership.
- **Regression Test & Retest:** Static scan (`0` `eval`/`exec`/`shell=True`) + `test_v8` + `test_v9_02` → **`PASSED`**.

### Control #24 — Remote Browser Worker Execution Isolation
- **Status:** **`PARTIAL`** *(Hardened worker code `PASS`; not deployed on Render Free due to `668.7 MB > 512 MB` RAM limit)* | **Severity:** High
- **Affected Files:** `browser-worker/app.py:59-64,149-290`, `backend/app/ai/agents/doneproof_engine.py:81-166`
- **Technical Explanation:** `browser-worker/app.py` (`v9.0.0`) enforces constant-time `X-Worker-Token` auth, `accept_downloads=False`, ephemeral isolated `BrowserContext`, `BoundedSemaphore(2)`, bounded timeouts (`<= 28s`), and allowlisted structured inspection only (no arbitrary JS strings from users/LLM). However, live production lacks a remote Chromium host/Cloudflare credentials, so production falls back safely and honestly to `http_dom_structural` (`verification_unavailable` for interactive checks).
- **Regression Test & Retest:** `test_v9_03_browser_worker_blocks_obfuscated_ips_and_ipv6_mapped_loopback` (`401` + `400`) → **Worker code `PASS`, Live host `PARTIAL` (external blocker)**.

### Control #25 — DNS Rebinding, Redirects & Unsafe Subresource Request Protection
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `browser-worker/app.py`, `backend/app/security/network_guard.py`, `backend/app/ai/agents/doneproof_engine.py`, `backend/app/ai/agents/document_agent.py`
- **Technical Explanation:** Pre-connection DNS pinning (`resolve_and_pin_public_ip` + `httpcore.connect_tcp` override in `network_guard.py` and `_WorkerPinnedSyncBackend` proxying every navigation, redirect `<= 4` hops, and subresource in `browser-worker/app.py`) combines with `service_workers="block"`, WebRTC UDP leak suppression, Chromium `--host-resolver-rules`, and post-connect `response.server_addr()` IP assertions.
- **Regression Test & Retest:** `test_corr_04` + `test_v9_03` → **`PASSED`**.

### Control #26 — Immutable Approved Brief Integrity
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/routers/briefs_router.py:79-175`, `backend/app/models/entities.py:284-316`
- **Technical Explanation:** Once mutually approved (`status == "approved"`), `BriefVersion` is immutable; editing spawns a new version (`version_number + 1`) requiring fresh two-party approvals with `expected_content_hash` (`409` on mismatch).
- **Regression Test & Retest:** `test_sec_06` (`0*64` hash rejected `409`) + `test_v5_15` → **`PASSED`**.

### Control #27 — Verification Result & Evidence Tampering Prevention
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/ai/agents/doneproof_engine.py`, `backend/app/routers/doneproof_router.py`, `backend/tests/test_v9_final_corrections.py`
- **Technical Explanation:** Evidence records are SHA-256 hashed (`content_hash`); verification runs compute SHA-256 `criterion_set_fingerprint` + `evidence_set_fingerprint` + `approved_brief_hash`; `record_criterion_human_review()` blocks freelancers (`403`) from approving their own obligations and requires an active mutually approved brief baseline (`409`); mutual waivers require valid `verification_run_id` owned by the project, non-stale run fingerprints, matching `approved_brief_hash`, distinct customer/freelancer approvers, and non-`verified` result; `POST /doneproof/accept` rejects missing/stale/mismatching runs (`409`).
- **Regression Test & Retest:** `test_corr_01` + `test_corr_02` + `test_v9_01` → **`PASSED`**.

### Control #28 — Scope Simulation Isolation & Approval Integrity
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/ai/agents/scope_simulator_engine.py`, `backend/app/routers/simulator_router.py`, `backend/app/routers/execution_router.py`
- **Technical Explanation:** Simulations are isolated sandboxes preferring mutually approved briefs (`baseline_mode="approved_scope"`), track `scenario_revision` and `scenario_content_hash`, strictly validate financial/schedule numerics via `parse_decimal_strict()` rejecting scientific notation, `NaN`, `Infinity`, malformed text, ambiguous commas, and negatives (`HTTP 400`), and detect baseline drift via 64-char canonical `baseline_fingerprint` (`409` on stale submit AND inside `review_change_request` transaction).
- **Regression Test & Retest:** `test_corr_03` + `test_v9_02` + `test_v8_scope_simulator` → **`PASSED`**.

### Control #29 — Independent Expectation Twin Submission Privacy
- **Status:** **`PASS`** | **Severity:** Critical
- **Affected Files:** `backend/app/routers/alignai_router.py:630-699`, `backend/app/ai/agents/briefdna_engine.py:321-366`
- **Technical Explanation:** Counterpart `PerspectiveSubmission` drafts are withheld (`counterpart_submission: null`) and excluded from BriefDNA graph nodes until BOTH freelancer and customer have submitted.
- **Regression Test & Retest:** `test_sec_06` (`PRIVATE_FREELANCER_MARGIN_SECRET_999` absent from customer `/alignai`) + `test_alignai_01` → **`PASSED`**.

### Control #30 — Malicious Document & Archive Processing Protection
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/security/auth.py:347-376`, `backend/app/ai/agents/document_agent.py:32-33,283-286`
- **Technical Explanation:** Defends against DOCX ZIP-bombs (max `500` archive entries, max `50 MB` uncompressed size, max `100x` compression ratio), zip-slip path traversal (`..` / leading slash blocked), non-DOCX ZIPs (`[Content_Types].xml`/`word/document.xml` required), image decompression bombs (`Image.MAX_IMAGE_PIXELS = 25_000_000`), and PDF page exhaustion (`MAX_PDF_PAGES = 60`).
- **Regression Test & Retest:** `test_sec_04` (simulated 1000x ratio DOCX bomb + `../../evil.sh` zip-slip) → **`PASSED` (`400`)**.

### Control #31 — AI Token Abuse, Computational Abuse & Denial-of-Wallet Protection
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/main.py:79-81,130-142`, `backend/app/config.py:36-38`, `backend/app/ai/providers/llm_provider.py:70-84`
- **Technical Explanation:** Combines `max_request_chars=25000`, `max_upload_mb=10`, bounded Groq fallback models (`[:3]`), bounded `llm_max_retries=2`, bounded output tokens, and dual `ai_ip` + `ai_user` sliding-window rate limits on every expensive AI endpoint.
- **Regression Test & Retest:** `test_sec_07` (`429` returned) → **`PASSED`**.

### Control #32 — Knowledge Graph Poisoning & Unsupported Relationship Injection Prevention
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/ai/agents/briefdna_engine.py:165-525`, `backend/app/routers/briefdna_router.py`
- **Technical Explanation:** Users and LLMs have zero direct write API to `GraphNode`/`GraphEdge`; graph nodes/edges are rebuilt deterministically via `sync_project_graph()` exclusively from verified DB tables, preserving visibility boundaries (`freelancer_only` edges propagate to edge visibility at line 137) and verification states (`proposed` vs `verified` vs `human_approved`).
- **Regression Test & Retest:** `test_sec_06` + `test_v9_04` → **`PASSED`**.

### Control #33 — Sensitive AI Prompts, Responses & Processing-Log Protection
- **Status:** **`PASS`** | **Severity:** Medium
- **Affected Files:** `backend/app/security/auth.py:117-140`, `backend/app/ai/providers/llm_provider.py:20-35`, `backend/app/routers/briefdna_router.py`
- **Technical Explanation:** Prompts exclude cross-project records and counterpart private drafts; error messages & audit logs pass through `redact_secrets()` scrubbing provider keys (`gsk_*`, `AIza*`, `sk-*`) and auth tokens.
- **Regression Test & Retest:** `test_sec_01` → **`PASSED`**.

### Control #34 — Concurrent Approval Race Conditions & Transaction Integrity
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/models/entities.py:307` (`uq_brief_approval_user`), `backend/app/routers/briefs_router.py:225-275`, `backend/app/routers/execution_router.py:660-690`
- **Technical Explanation:** DB `UniqueConstraint("brief_version_id", "user_id")` prevents duplicate approvals; `briefs_router.py:250` catches `IntegrityError` under concurrent double-clicks, rolls back cleanly, and returns an idempotent status response without 500 errors. Scope changes linked to `ScopeSimulation` revalidate `baseline_fingerprint` atomically inside `review_change_request`.
- **Regression Test & Retest:** `test_sec_06` + `test_v9_02` + `test_v5_15` → **`PASSED`**.

### Control #35 — Independent AI Provider Credential Isolation
- **Status:** **`PASS`** | **Severity:** High
- **Affected Files:** `backend/app/config.py:39-53`, `backend/app/ai/providers/llm_provider.py`, `backend/app/ai/models/neural_models.py`, `backend/app/ai/agents/document_agent.py:87-91`
- **Technical Explanation:** Text inference (`LLM_API_KEY` → Groq `openai/gpt-oss-120b`), hosted embeddings/vision/audio (`GEMINI_API_KEY` → Gemini `gemini-embedding-001` & `gemini-flash-latest`), local NLI (`cross-encoder/nli-deberta-v3-xsmall` INT8 ONNX), and worker token (`DONEPROOF_BROWSER_WORKER_TOKEN`) are isolated per service with zero fallback bleed across keys.
- **Regression Test & Retest:** Live `/api/ready` (`fallback_mode: false`, `embedding_is_neural: true`, `nli_is_neural: true`) → **`PASSED`**.

---

## Live Production Security & E2E Verification (`https://briefready-api-2hy9.onrender.com` & `https://briefready-flax.vercel.app`)

- **Live Deployed Runtime (`2026-12-10`):**
  - Render Deploy ID: `dep-dcd9ifpksfps739qvqcg` (`21cb278`, `version: 9.0.0`, Neon Alembic head `h8c2e365f1a6`)
  - Vercel Frontend Commit: `ebe2193b03065c47e1526d5a50b76e783853167e` (with same-origin `/api/*` rewrite proxy active)
  - Live Security Probes (`21cb278`): cookie-only `/api/auth/me` via `briefready-flax.vercel.app` **`200 OK`**, `CORS`/`CSRF` untrusted Origin blocked **`403`**, BOLA outsider `/briefdna` blocked **`403`**, `parse_decimal_strict` (`1e5`, `NaN`) blocked **`400`**, logout `HttpOnly; Max-Age=0; Path=/` -> subsequent `/api/auth/me` **`401`**, live `/api/ready` **`fallback_mode: false`**, **`embedding_is_neural: true`**, **`nli_is_neural: true`**.
  - Post-Release Two-Browser Live E2E (`docs/evaluation/public_deployment_verification.json`): **`42 / 42` (`100.0%`) PASSED**, `0` page errors, `0` localhost requests, Render post-E2E memory **`421.2 MB` cgroup / `495.3 MB` RSS** (`< 512 MB` cap).
  - Unresolved Live Item: Interactive remote `browser-worker` hosting (`Control #24` `PARTIAL`) awaits user-approved `>= 1 GB` host; native non-owner Neon RLS (`Control #11` `PARTIAL`) awaits staging verification.
