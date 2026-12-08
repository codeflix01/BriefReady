# BriefReady V5 — Dashboard Synchronisation & Brief Draft Approval Root-Cause & Regression Report

**Fix Scope:** Critical Freelancer Brief Draft Approval Failure + Complete Two-Dashboard Live Synchronisation (`Freelancer ↔ Customer`).  
**Archive Delivered:** `BriefReady_V5_FINAL_SYNC_FIXED_Source.zip`  
**Verification:** **25 / 25** Live Two-Browser Chrome E2E Steps PASSED + **5 / 5** Edge Cases PASSED + **73 / 73** Clean-DB Backend Pytest PASSED + **3 / 3** Frontend Vitest PASSED + `tsc --noEmit && vite build` (0 errors).

---

## 1. Actual Root Causes Identified (Forensic Inspection of Live DB & Source Code)

1. **Root Cause #1 (Primary) — Same-Browser Multi-Tab Session Token Overwrite (`frontend/src/services/api.ts`, `AuthContext.tsx`, `InviteAcceptPage.tsx`):**
   - Inspecting the live SQLite database (`Verified_Source/BriefReady_V5/backend/briefready_dev.db`) from actual team testing revealed `brief_approvals` recorded **two `customer` approvals (`v1`, `v2`) and ZERO `freelancer` approvals**, even when the freelancer clicked Approve!
   - **Why:** `getStoredToken()` / `setStoredToken()` used shared `window.localStorage['briefready_token']` across all browser tabs. When the freelancer opened the customer invitation link in a second tab of the same browser (`InviteAcceptPage.tsx`), accepting the invite overwrote `localStorage['briefready_token']` with the **Customer's** Bearer token. When switching back to the Freelancer tab and clicking Approve, `api.approveBrief()` silently sent the **Customer's token**, so the backend recorded/replayed a customer approval instead of a freelancer approval!
   - **Fix:** Switched active session token storage to **per-tab `sessionStorage` first** (pinning each tab to its own session token on first read), updated `setStoredToken(token, { tabOnly })`, and passed `{ tabOnly: true }` in `InviteAcceptPage.tsx` so accepting a customer invitation never overwrites an open freelancer tab's token in the same browser.
2. **Root Cause #2 — Stale Background Poll Race Condition Overwriting Fresh Approval (`ProjectWorkspacePage.tsx`, `CustomerPortalPage.tsx`):**
   - Neither `loadAll()` nor `loadPortal()` tracked a monotonic request sequence number. If a background poll started just before `handleApproveBrief()` and resolved afterward, it overwrote React state back to the pre-approval draft.
   - **Fix:** Added monotonic `syncSeqRef` guards on both dashboards, immediately patched `detail.briefs` from the `POST /api/briefs/{id}/approve` response before triggering full refresh, and auto-reloaded latest draft version/hash cleanly on `409 Conflict`.
3. **Root Cause #3 — Spurious Duplicate `Revised Draft v2` on Identical Reanalysis & Older-Draft Approval Guard (`project_service.py`, `briefs_router.py`):**
   - When background clarification reanalysis completed after a single-party approval (`status == 'under_review'`), `run_and_persist_project_analysis()` unconditionally spawned `Revised Draft v2` even if `markdown_text` was hash-identical.
   - **Fix:** Deduplicated identical content hashes (`if latest_brief.content_hash == new_brief_hash: pass`), enforced latest-version approval check in `POST /api/briefs/{id}/approve` (`409` if approving an older non-latest draft), and standardized exact user-facing status messages across both backend & frontend:
     - `"Freelancer approved. Awaiting customer approval."`
     - `"Customer approved. Awaiting freelancer approval."`
     - `"Mutually approved — ready for execution."`
4. **Root Cause #4 — Missing Auto-Sync in `AlignAIPanel.tsx` & Sluggish 8s Polling (`AlignAIPanel.tsx`, `ProjectWorkspacePage.tsx`, `CustomerPortalPage.tsx`):**
   - `AlignAIPanel.tsx` only fetched on initial mount (`useEffect(..., [projectId])`) and never automatically synced counterpart Expectation Twin submissions, AlignAI comparisons, or Scope Mediator resolutions.
   - **Fix:** Added visibility-aware **3-second** silent auto-sync polling + window `focus`/`visibilitychange` instant refresh to `AlignAIPanel.tsx`, `ProjectWorkspacePage.tsx`, and `CustomerPortalPage.tsx` while strictly preserving unsaved inputs and private drafts (`responses`, `freeform`, `proposalText`, comment/feedback drafts).
5. **Root Cause #5 — Shared Content Hash, Brief Version History & Empty State Parity:**
   - Added shared **Content Hash** and **Brief Version History** to Customer Portal `Approve Project Brief` so both dashboards visually prove they reference the exact same immutable brief version & SHA-256 hash.
   - Unified button label to **`Approve Draft v{N}`** on both dashboards and added an explicit empty-state `Generate Project Brief` action if `!latestBrief`.

---

## 2. Complete 25-Step Live Two-Browser Chrome Verification (`scripts/e2e_v5_sync_approval_25step.py`)

Executed against live isolated V5 backend (port `8011`) + live Vite frontend (port `5179`) in two simultaneous Google Chrome browser sessions (`Browser A: Freelancer`, `Browser B: Customer`). Full machine-readable output saved in `docs/evaluation/v5_sync_25step_report.json`:

| Step | Verified Live Action (Zero Manual Reloads on Sync Steps) | Result |
|---|---|---|
| 1–3 | Freelancer creates project → generates invite → Customer joins exact same `project_id` | **PASS** |
| 4–5 | Customer uploads `customer_reference_addendum.docx` → Freelancer automatically sees `SRC-002` | **PASS** |
| 6–7 | Customer answers clarification question → Freelancer automatically receives exact answer | **PASS** |
| 8–10 | Independent Expectation Twin submissions → AlignAI comparison auto-synced to both → mutual Scope Mediator resolution | **PASS** |
| 11–13 | Freelancer opens brief (`View Project Brief`) → clicks `Approve Draft` → SQLite `brief_approvals` & `under_review` persisted | **PASS** (`16_freelancer_brief_approval_fixed.png`) |
| 14 | Customer Portal automatically displays `"Freelancer approved. Awaiting customer approval."` & exact shared content hash | **PASS** (`17_customer_sees_freelancer_approval.png`) |
| 15–16 | Customer approves exact same brief version → BOTH dashboards automatically show `"Mutually approved — ready for execution."` + identical `brief_version_id` & SHA-256 hash in SQLite | **PASS** (`18_mutual_approval_freelancer.png`, `19_mutual_approval_customer.png`) |
| 17–19 | Freelancer generates AI Execution Plan → marks task Completed → Customer BriefSync automatically updates progress % | **PASS** (`20_customer_auto_progress_sync.png`) |
| 20–21 | Freelancer posts shared progress note → Customer automatically sees progress note | **PASS** (`21_shared_progress_notes_sync.png`) |
| 22–23 | Customer submits feedback → Freelancer automatically receives feedback | **PASS** (`22_customer_feedback_sync_freelancer.png`) |
| 24 | Full browser reload (`page.reload()`) on BOTH Browser A & Browser B confirms persistence | **PASS** |
| 25 | **Backend process terminated & restarted** → both browsers reloaded → mutual approval, progress, notes & feedback all persisted | **PASS** |

### Edge-Case & Security Verification (5 / 5 Passed)
- **Same-browser two-tab token isolation (`sessionStorage`):** **PASS** (Tab 2 customer token never overwrites Tab 1 freelancer token).
- **Duplicate approval (`idempotent_replay: true`):** **PASS** (HTTP `200`, zero duplicate DB rows).
- **Stale brief content hash:** **PASS** (HTTP `409 Conflict`).
- **Failed network request recovery (`route.abort()`):** **PASS** (clean error alert displayed, UI intact, subsequent approval succeeded).
- **Unauthorised cross-project access:** **PASS** (HTTP `403 Forbidden` on both project GET and brief approve).
- **Page / Console Errors:** **0**.
