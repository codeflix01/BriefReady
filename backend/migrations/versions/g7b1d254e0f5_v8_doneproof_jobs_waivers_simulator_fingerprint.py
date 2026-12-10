"""v8 doneproof verification jobs, strict scope binding, waivers & simulator baseline fingerprint

Revision ID: g7b1d254e0f5
Revises: f6a0c143d9e4
Create Date: 2026-12-10 13:05:00.000000
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "g7b1d254e0f5"
down_revision = "f6a0c143d9e4"
branch_labels = None
depends_on = None


def _col_names(table: str) -> set[str]:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    return {c["name"] for c in insp.get_columns(table)}


def upgrade() -> None:
    # 1. scope_simulations: canonical baseline fingerprint + separate customer price field
    ss_cols = _col_names("scope_simulations")
    with op.batch_alter_table("scope_simulations") as batch_op:
        if "baseline_fingerprint" not in ss_cols:
            batch_op.add_column(sa.Column("baseline_fingerprint", sa.String(length=64), nullable=True))
            batch_op.create_index("ix_scope_simulations_baseline_fingerprint", ["baseline_fingerprint"])
        if "proposed_customer_price_str" not in ss_cols:
            batch_op.add_column(sa.Column("proposed_customer_price_str", sa.String(length=32), nullable=True))

    # 2. acceptance_criteria: strict approved-brief binding + mutual criterion approval + human review
    ac_cols = _col_names("acceptance_criteria")
    with op.batch_alter_table("acceptance_criteria") as batch_op:
        if "approved_brief_hash" not in ac_cols:
            batch_op.add_column(sa.Column("approved_brief_hash", sa.String(length=64), nullable=True))
        if "criterion_version" not in ac_cols:
            batch_op.add_column(sa.Column("criterion_version", sa.Integer(), nullable=False, server_default="1"))
        if "freelancer_approved_by_id" not in ac_cols:
            batch_op.add_column(sa.Column("freelancer_approved_by_id", sa.String(length=36), nullable=True))
        if "customer_approved_by_id" not in ac_cols:
            batch_op.add_column(sa.Column("customer_approved_by_id", sa.String(length=36), nullable=True))
        if "human_review_status" not in ac_cols:
            batch_op.add_column(sa.Column("human_review_status", sa.String(length=32), nullable=True))
        if "human_review_note" not in ac_cols:
            batch_op.add_column(sa.Column("human_review_note", sa.Text(), nullable=True))
        if "human_reviewed_by_name" not in ac_cols:
            batch_op.add_column(sa.Column("human_reviewed_by_name", sa.String(length=180), nullable=True))
        if "human_reviewed_at" not in ac_cols:
            batch_op.add_column(sa.Column("human_reviewed_at", sa.DateTime(timezone=True), nullable=True))

    # 3. verification_runs: full persistent verification job lifecycle metadata
    vr_cols = _col_names("verification_runs")
    with op.batch_alter_table("verification_runs") as batch_op:
        if "approved_brief_hash" not in vr_cols:
            batch_op.add_column(sa.Column("approved_brief_hash", sa.String(length=64), nullable=True))
        if "worker_execution_id" not in vr_cols:
            batch_op.add_column(sa.Column("worker_execution_id", sa.String(length=80), nullable=True))
        if "criterion_ids_json" not in vr_cols:
            batch_op.add_column(sa.Column("criterion_ids_json", sa.JSON(), nullable=False, server_default="[]"))
        if "evidence_ids_json" not in vr_cols:
            batch_op.add_column(sa.Column("evidence_ids_json", sa.JSON(), nullable=False, server_default="[]"))
        if "requested_methods_json" not in vr_cols:
            batch_op.add_column(sa.Column("requested_methods_json", sa.JSON(), nullable=False, server_default="[]"))
        if "screenshots_json" not in vr_cols:
            batch_op.add_column(sa.Column("screenshots_json", sa.JSON(), nullable=False, server_default="[]"))
        if "error_message" not in vr_cols:
            batch_op.add_column(sa.Column("error_message", sa.Text(), nullable=True))
        if "started_at" not in vr_cols:
            batch_op.add_column(sa.Column("started_at", sa.DateTime(timezone=True), nullable=True))

    # 4. project_acceptances: explicit waiver audit + blocking summary + approved brief hash
    pa_cols = _col_names("project_acceptances")
    with op.batch_alter_table("project_acceptances") as batch_op:
        if "approved_brief_hash" not in pa_cols:
            batch_op.add_column(sa.Column("approved_brief_hash", sa.String(length=64), nullable=True))
        if "waiver_reason" not in pa_cols:
            batch_op.add_column(sa.Column("waiver_reason", sa.Text(), nullable=True))
        if "waivers_json" not in pa_cols:
            batch_op.add_column(sa.Column("waivers_json", sa.JSON(), nullable=False, server_default="[]"))
        if "blocking_summary_json" not in pa_cols:
            batch_op.add_column(sa.Column("blocking_summary_json", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    with op.batch_alter_table("project_acceptances") as batch_op:
        for col in ("blocking_summary_json", "waivers_json", "waiver_reason", "approved_brief_hash"):
            if col in _col_names("project_acceptances"):
                batch_op.drop_column(col)

    with op.batch_alter_table("verification_runs") as batch_op:
        for col in (
            "started_at",
            "error_message",
            "screenshots_json",
            "requested_methods_json",
            "evidence_ids_json",
            "criterion_ids_json",
            "worker_execution_id",
            "approved_brief_hash",
        ):
            if col in _col_names("verification_runs"):
                batch_op.drop_column(col)

    with op.batch_alter_table("acceptance_criteria") as batch_op:
        for col in (
            "human_reviewed_at",
            "human_reviewed_by_name",
            "human_review_note",
            "human_review_status",
            "customer_approved_by_id",
            "freelancer_approved_by_id",
            "criterion_version",
            "approved_brief_hash",
        ):
            if col in _col_names("acceptance_criteria"):
                batch_op.drop_column(col)

    with op.batch_alter_table("scope_simulations") as batch_op:
        if "proposed_customer_price_str" in _col_names("scope_simulations"):
            batch_op.drop_column("proposed_customer_price_str")
        if "baseline_fingerprint" in _col_names("scope_simulations"):
            batch_op.drop_index("ix_scope_simulations_baseline_fingerprint")
            batch_op.drop_column("baseline_fingerprint")
