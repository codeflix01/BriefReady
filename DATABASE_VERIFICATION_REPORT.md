# BriefReady V4 — Database Schema & Data Integrity Verification Report

**Date:** 2026-12-07  
**ORM / Migration Engine:** SQLAlchemy 2.0 + Alembic (4 sequential revisions)

## 1. Schema Inventory (26 Normalized Tables)
- **Core Auth & Collaboration (22 V1/V2/V3 tables):** `users`, `sessions`, `projects`, `project_members`, `invitations`, `source_documents`, `source_chunks`, `analysis_runs`, `requirements`, `requirement_evidence`, `clarification_questions`, `clarification_answers`, `brief_versions`, `brief_approvals`, `milestones`, `tasks`, `task_dependencies`, `project_comments`, `change_requests`, `notifications`, `project_embeddings`, `audit_logs`.
- **New V4 AlignAI Tables (4 tables):**
  - `perspective_submissions` (FK `projects.id`, `users.id`, indexed on `(project_id, role)`)
  - `alignment_runs` (FK `projects.id`, `perspective_submissions.id`)
  - `alignment_findings` (FK `alignment_runs.id`, `projects.id`, `requirements.id`, indexed on `(project_id, alignment_status)`)
  - `alignment_resolutions` (FK `alignment_findings.id`, `projects.id`, `requirements.id`, `brief_versions.id`, `users.id`)

## 2. Verified Migration Chain (Fresh Database Upgrade)
Executed against a brand-new SQLite database via `alembic upgrade head` (`ALEMBIC_V4_EXIT=0`):
1. `182bdbfbc4de_initial_schema.py` (22 core tables)
2. `57147f09dd09_v2_neural_embeddings_otp_metadata.py` (384d embedding metadata, OTP fields, processing mode)
3. `c3a9f812b4e1_v3_dynamic_intelligence_fields.py` (`stage_modes`, `critic_summary`, `domain_profile`, `priority_source`, `priority_justification`, `decision_id`, `estimated_effort`, `assumptions`)
4. `d4e8a921f7b2_v4_alignai_expectation_mediator.py` (4 AlignAI tables + indexes)

## 3. Data Integrity & Concurrency Checks Verified
- **Foreign Keys & Cascade Deletes:** `PRAGMA foreign_keys=ON`, WAL journal mode, and `busy_timeout=15000` enforced on SQLite; native `pgvector` cosine distance path supported on PostgreSQL.
- **Uniqueness Constraints:** `uq_project_member`, `uq_brief_version`, `uq_brief_approval_user`, `uq_task_dependency`.
- **Immutable Approved Brief Versions:** Verified in `test_alignai_09_11_12_mediation_mutual_resolution_and_immutable_brief` and E2E Step 13 that approving a scope change or AlignAI resolution NEVER mutates an `approved` brief's `content_hash` — it always creates a new `Revised Draft` version.
- **Two-Browser Persistence:** Verified across 16 steps in Playwright with two independent browser contexts (Freelancer Context A + Customer Context B).
