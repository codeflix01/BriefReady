"""v3_dynamic_intelligence_fields

Revision ID: c3a9f812b4e1
Revises: 57147f09dd09
Create Date: 2026-12-07 16:33:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "c3a9f812b4e1"
down_revision = "57147f09dd09"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("analysis_runs", sa.Column("stage_modes", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("analysis_runs", sa.Column("critic_summary", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("analysis_runs", sa.Column("domain_profile", sa.JSON(), nullable=False, server_default="{}"))

    op.add_column("requirements", sa.Column("priority_source", sa.String(length=32), nullable=False, server_default="ai_suggested"))
    op.add_column("requirements", sa.Column("priority_justification", sa.Text(), nullable=True))
    op.add_column("requirements", sa.Column("verification_label", sa.String(length=48), nullable=False, server_default="Needs review"))

    op.add_column("clarification_questions", sa.Column("decision_id", sa.String(length=80), nullable=False, server_default=""))
    op.add_column("clarification_questions", sa.Column("priority_justification", sa.Text(), nullable=True))
    op.add_column("clarification_questions", sa.Column("affected_deliverables", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("clarification_questions", sa.Column("related_requirement_ids", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("clarification_questions", sa.Column("generation_mode", sa.String(length=48), nullable=False, server_default="deterministic_fallback"))

    op.add_column("tasks", sa.Column("estimated_effort", sa.String(length=64), nullable=True))
    op.add_column("tasks", sa.Column("assumptions", sa.JSON(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("tasks", "assumptions")
    op.drop_column("tasks", "estimated_effort")

    op.drop_column("clarification_questions", "generation_mode")
    op.drop_column("clarification_questions", "related_requirement_ids")
    op.drop_column("clarification_questions", "affected_deliverables")
    op.drop_column("clarification_questions", "priority_justification")
    op.drop_column("clarification_questions", "decision_id")

    op.drop_column("requirements", "verification_label")
    op.drop_column("requirements", "priority_justification")
    op.drop_column("requirements", "priority_source")

    op.drop_column("analysis_runs", "domain_profile")
    op.drop_column("analysis_runs", "critic_summary")
    op.drop_column("analysis_runs", "stage_modes")
