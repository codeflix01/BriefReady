"""v5 alignai version locking, exact span provenance & idempotency

Revision ID: e5f9b032c8d3
Revises: d4e8a921f7b2
Create Date: 2026-12-07 18:28:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5f9b032c8d3"
down_revision: Union[str, Sequence[str], None] = "d4e8a921f7b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("alignment_runs", sa.Column("customer_submission_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("alignment_runs", sa.Column("freelancer_submission_version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("alignment_runs", sa.Column("is_stale", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("alignment_runs", sa.Column("stale_reason", sa.String(length=240), nullable=True))
    op.create_index("ix_alignment_runs_proj_stale", "alignment_runs", ["project_id", "is_stale"], unique=False)

    op.add_column("alignment_findings", sa.Column("customer_evidence_span_json", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("alignment_findings", sa.Column("freelancer_evidence_span_json", sa.JSON(), nullable=False, server_default="{}"))
    op.add_column("alignment_findings", sa.Column("original_evidence_meta_json", sa.JSON(), nullable=False, server_default="{}"))

    op.add_column("alignment_resolutions", sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("alignment_resolutions", sa.Column("sync_summary_json", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("alignment_resolutions", "sync_summary_json")
    op.drop_column("alignment_resolutions", "applied_at")

    op.drop_column("alignment_findings", "original_evidence_meta_json")
    op.drop_column("alignment_findings", "freelancer_evidence_span_json")
    op.drop_column("alignment_findings", "customer_evidence_span_json")

    op.drop_index("ix_alignment_runs_proj_stale", table_name="alignment_runs")
    op.drop_column("alignment_runs", "stale_reason")
    op.drop_column("alignment_runs", "is_stale")
    op.drop_column("alignment_runs", "freelancer_submission_version")
    op.drop_column("alignment_runs", "customer_submission_version")
