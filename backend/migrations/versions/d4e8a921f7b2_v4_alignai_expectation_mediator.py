"""v4_alignai_expectation_mediator

Revision ID: d4e8a921f7b2
Revises: c3a9f812b4e1
Create Date: 2026-12-07 17:24:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "d4e8a921f7b2"
down_revision = "c3a9f812b4e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "perspective_submissions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_name", sa.String(length=180), nullable=False, server_default=""),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="draft"),
        sa.Column("prompts_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("responses_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("freeform_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_perspective_proj_role", "perspective_submissions", ["project_id", "role"])

    op.create_table(
        "alignment_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("customer_submission_id", sa.String(length=36), sa.ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("freelancer_submission_id", sa.String(length=36), sa.ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("alignment_score", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("score_formula", sa.Text(), nullable=False, server_default=""),
        sa.Column("score_breakdown", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("critical_mismatches", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("processing_mode", sa.String(length=48), nullable=False, server_default="deterministic_fallback"),
        sa.Column("stage_modes", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "alignment_findings",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("alignment_run_id", sa.String(length=36), sa.ForeignKey("alignment_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("topic_title", sa.String(length=220), nullable=False),
        sa.Column("customer_statement", sa.Text(), nullable=True),
        sa.Column("freelancer_statement", sa.Text(), nullable=True),
        sa.Column("original_evidence_quote", sa.Text(), nullable=True),
        sa.Column("original_source_code", sa.String(length=48), nullable=True),
        sa.Column("alignment_status", sa.String(length=40), nullable=False, server_default="awaiting_clarification"),
        sa.Column("disagreement_category", sa.String(length=48), nullable=False, server_default="different_interpretation"),
        sa.Column("exact_difference", sa.Text(), nullable=False, server_default=""),
        sa.Column("why_it_matters", sa.Text(), nullable=False, server_default=""),
        sa.Column("impact_level", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("neutral_options_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("mediation_evidence_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_alignment_findings_proj_status", "alignment_findings", ["project_id", "alignment_status"])

    op.create_table(
        "alignment_resolutions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("finding_id", sa.String(length=36), sa.ForeignKey("alignment_findings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("customer_submission_id", sa.String(length=36), sa.ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("freelancer_submission_id", sa.String(length=36), sa.ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolution_type", sa.String(length=40), nullable=False, server_default="revised_wording"),
        sa.Column("proposed_text", sa.Text(), nullable=False),
        sa.Column("source_references", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("proposed_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("proposed_by_role", sa.String(length=32), nullable=False),
        sa.Column("proposed_by_name", sa.String(length=180), nullable=False),
        sa.Column("customer_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("freelancer_approved", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("customer_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("freelancer_approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approval_status", sa.String(length=32), nullable=False, server_default="pending_counterpart_approval"),
        sa.Column("resulting_brief_version_id", sa.String(length=36), sa.ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("alignment_resolutions")
    op.drop_index("ix_alignment_findings_proj_status", table_name="alignment_findings")
    op.drop_table("alignment_findings")
    op.drop_table("alignment_runs")
    op.drop_index("ix_perspective_proj_role", table_name="perspective_submissions")
    op.drop_table("perspective_submissions")
