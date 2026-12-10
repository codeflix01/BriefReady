"""v9 strict verification run fingerprinting, mutual acceptance waivers & simulator approved baseline

Revision ID: h8c2e365f1a6
Revises: g7b1d254e0f5
Create Date: 2026-12-10 14:00:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "h8c2e365f1a6"
down_revision = "g7b1d254e0f5"
branch_labels = None
depends_on = None


def _table_names() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def _col_names(table: str) -> set[str]:
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    # 1. scope_simulations: approved vs draft baseline mode, scenario revision/hash, currency
    ss_cols = _col_names("scope_simulations")
    with op.batch_alter_table("scope_simulations") as batch_op:
        if "baseline_mode" not in ss_cols:
            batch_op.add_column(sa.Column("baseline_mode", sa.String(length=32), nullable=False, server_default="approved_scope"))
        if "scenario_revision" not in ss_cols:
            batch_op.add_column(sa.Column("scenario_revision", sa.Integer(), nullable=False, server_default="1"))
        if "scenario_content_hash" not in ss_cols:
            batch_op.add_column(sa.Column("scenario_content_hash", sa.String(length=64), nullable=True))
        if "currency" not in ss_cols:
            batch_op.add_column(sa.Column("currency", sa.String(length=12), nullable=False, server_default="USD"))

    # 2. verification_runs: deterministic criterion/evidence set fingerprints & method version
    vr_cols = _col_names("verification_runs")
    with op.batch_alter_table("verification_runs") as batch_op:
        if "criterion_set_fingerprint" not in vr_cols:
            batch_op.add_column(sa.Column("criterion_set_fingerprint", sa.String(length=64), nullable=True))
        if "evidence_set_fingerprint" not in vr_cols:
            batch_op.add_column(sa.Column("evidence_set_fingerprint", sa.String(length=64), nullable=True))
        if "method_version" not in vr_cols:
            batch_op.add_column(sa.Column("method_version", sa.String(length=32), nullable=False, server_default="v9.0"))

    # 3. acceptance_waivers: mutual two-party waiver table for failed/unverified contractual criteria
    if "acceptance_waivers" not in _table_names():
        op.create_table(
            "acceptance_waivers",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
            sa.Column("criterion_id", sa.String(length=36), sa.ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=False),
            sa.Column("brief_version_id", sa.String(length=36), sa.ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_brief_hash", sa.String(length=64), nullable=True),
            sa.Column("verification_run_id", sa.String(length=36), sa.ForeignKey("verification_runs.id", ondelete="SET NULL"), nullable=True),
            sa.Column("requested_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("requested_by_role", sa.String(length=32), nullable=False),
            sa.Column("requested_by_name", sa.String(length=180), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("freelancer_approved_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("customer_approved_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="pending_counterpart"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.create_index("ix_acceptance_waivers_project_id", "acceptance_waivers", ["project_id"])
        op.create_index("ix_acceptance_waivers_criterion_id", "acceptance_waivers", ["criterion_id"])
        op.create_index("ix_acceptance_waivers_proj_crit", "acceptance_waivers", ["project_id", "criterion_id"])


def downgrade() -> None:
    if "acceptance_waivers" in _table_names():
        op.drop_index("ix_acceptance_waivers_proj_crit", table_name="acceptance_waivers")
        op.drop_index("ix_acceptance_waivers_criterion_id", table_name="acceptance_waivers")
        op.drop_index("ix_acceptance_waivers_project_id", table_name="acceptance_waivers")
        op.drop_table("acceptance_waivers")

    with op.batch_alter_table("verification_runs") as batch_op:
        for col in ("method_version", "evidence_set_fingerprint", "criterion_set_fingerprint"):
            if col in _col_names("verification_runs"):
                batch_op.drop_column(col)

    with op.batch_alter_table("scope_simulations") as batch_op:
        for col in ("currency", "scenario_content_hash", "scenario_revision", "baseline_mode"):
            if col in _col_names("scope_simulations"):
                batch_op.drop_column(col)
