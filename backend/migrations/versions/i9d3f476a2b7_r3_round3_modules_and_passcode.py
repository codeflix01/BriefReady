"""r3 round3 isolated tables and optional invitation passcode

Revision ID: i9d3f476a2b7
Revises: h8c2e365f1a6
Create Date: 2026-12-12 13:40:00.000000
"""

from typing import Sequence, Union

from alembic import context, op
import sqlalchemy as sa


revision: str = "i9d3f476a2b7"
down_revision: Union[str, Sequence[str], None] = "h8c2e365f1a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _existing_tables_and_invitation_cols() -> tuple[set[str], set[str]]:
    if context.is_offline_mode():
        return set(), set()
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    inv_cols = {c["name"] for c in inspector.get_columns("invitations")} if "invitations" in tables else set()
    return tables, inv_cols


def upgrade() -> None:
    existing_tables, inv_cols = _existing_tables_and_invitation_cols()

    if "r3_graph_nodes" not in existing_tables:
        op.create_table(
            "r3_graph_nodes",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("node_key", sa.String(length=120), nullable=False),
            sa.Column("node_type", sa.String(length=40), nullable=False),
            sa.Column("label", sa.String(length=300), nullable=False),
            sa.Column("canonical_key", sa.String(length=120), nullable=False),
            sa.Column("status", sa.String(length=40), nullable=False),
            sa.Column("visibility", sa.String(length=32), nullable=False),
            sa.Column("owner_user_id", sa.String(length=36), nullable=True),
            sa.Column("source_ref", sa.String(length=120), nullable=True),
            sa.Column("source_quote", sa.Text(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_graph_nodes_project_id", "r3_graph_nodes", ["project_id"])
        op.create_index("ix_r3_graph_nodes_proj_type", "r3_graph_nodes", ["project_id", "node_type"])
        op.create_index("ix_r3_graph_nodes_proj_canon", "r3_graph_nodes", ["project_id", "canonical_key"])

    if "r3_graph_edges" not in existing_tables:
        op.create_table(
            "r3_graph_edges",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("from_node_id", sa.String(length=36), nullable=False),
            sa.Column("to_node_id", sa.String(length=36), nullable=False),
            sa.Column("relation_type", sa.String(length=48), nullable=False),
            sa.Column("weight", sa.Float(), nullable=False),
            sa.Column("evidence_quote", sa.Text(), nullable=True),
            sa.Column("visibility", sa.String(length=32), nullable=False),
            sa.Column("metadata_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["from_node_id"], ["r3_graph_nodes.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["to_node_id"], ["r3_graph_nodes.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_graph_edges_project_id", "r3_graph_edges", ["project_id"])
        op.create_index("ix_r3_graph_edges_from_node_id", "r3_graph_edges", ["from_node_id"])
        op.create_index("ix_r3_graph_edges_to_node_id", "r3_graph_edges", ["to_node_id"])

    if "r3_cross_document_conflicts" not in existing_tables:
        op.create_table(
            "r3_cross_document_conflicts",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("title", sa.String(length=240), nullable=False),
            sa.Column("conflict_type", sa.String(length=48), nullable=False),
            sa.Column("severity", sa.String(length=16), nullable=False),
            sa.Column("statement_a", sa.Text(), nullable=False),
            sa.Column("source_a_ref", sa.String(length=120), nullable=False),
            sa.Column("statement_b", sa.Text(), nullable=False),
            sa.Column("source_b_ref", sa.String(length=120), nullable=False),
            sa.Column("nli_contradiction_score", sa.Float(), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("resolution_note", sa.Text(), nullable=True),
            sa.Column("resolved_by_id", sa.String(length=36), nullable=True),
            sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_cross_document_conflicts_project_id", "r3_cross_document_conflicts", ["project_id"])
        op.create_index("ix_r3_cross_conflicts_proj_status", "r3_cross_document_conflicts", ["project_id", "status"])

    if "r3_scope_simulations" not in existing_tables:
        op.create_table(
            "r3_scope_simulations",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("created_by_id", sa.String(length=36), nullable=False),
            sa.Column("creator_role", sa.String(length=32), nullable=False),
            sa.Column("name", sa.String(length=180), nullable=False),
            sa.Column("scenario_type", sa.String(length=48), nullable=False),
            sa.Column("baseline_brief_version_id", sa.String(length=36), nullable=True),
            sa.Column("baseline_fingerprint", sa.String(length=64), nullable=False),
            sa.Column("team_size", sa.Integer(), nullable=False),
            sa.Column("daily_capacity_hours", sa.Float(), nullable=False),
            sa.Column("freelancer_internal_rate_per_hour", sa.Float(), nullable=True),
            sa.Column("customer_quoted_rate_per_hour", sa.Float(), nullable=False),
            sa.Column("buffer_pct", sa.Float(), nullable=False),
            sa.Column("baseline_duration_days", sa.Float(), nullable=False),
            sa.Column("simulated_duration_days", sa.Float(), nullable=False),
            sa.Column("baseline_cost", sa.Float(), nullable=False),
            sa.Column("simulated_cost", sa.Float(), nullable=False),
            sa.Column("critical_path_task_ids", sa.JSON(), nullable=False),
            sa.Column("schedule_result_json", sa.JSON(), nullable=False),
            sa.Column("is_shared_with_customer", sa.Boolean(), nullable=False),
            sa.Column("is_stale", sa.Boolean(), nullable=False),
            sa.Column("stale_reason", sa.String(length=240), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["baseline_brief_version_id"], ["brief_versions.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_scope_simulations_project_id", "r3_scope_simulations", ["project_id"])
        op.create_index("ix_r3_scope_sim_proj_stale", "r3_scope_simulations", ["project_id", "is_stale"])

    if "r3_simulation_task_overrides" not in existing_tables:
        op.create_table(
            "r3_simulation_task_overrides",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("simulation_id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("task_id", sa.String(length=36), nullable=False),
            sa.Column("override_hours", sa.Float(), nullable=True),
            sa.Column("override_status", sa.String(length=32), nullable=False),
            sa.Column("dependency_override_ids", sa.JSON(), nullable=True),
            sa.Column("note", sa.String(length=300), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["simulation_id"], ["r3_scope_simulations.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_simulation_task_overrides_simulation_id", "r3_simulation_task_overrides", ["simulation_id"])

    if "r3_acceptance_criteria" not in existing_tables:
        op.create_table(
            "r3_acceptance_criteria",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("approved_brief_version_id", sa.String(length=36), nullable=False),
            sa.Column("brief_content_hash", sa.String(length=64), nullable=False),
            sa.Column("criterion_code", sa.String(length=24), nullable=False),
            sa.Column("title", sa.String(length=240), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("verification_mode", sa.String(length=32), nullable=False),
            sa.Column("source_requirement_id", sa.String(length=36), nullable=True),
            sa.Column("source_quote", sa.Text(), nullable=True),
            sa.Column("is_exclusion_check", sa.Boolean(), nullable=False),
            sa.Column("expected_selector_or_pattern", sa.String(length=300), nullable=True),
            sa.Column("criterion_version", sa.Integer(), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("last_verified_run_id", sa.String(length=36), nullable=True),
            sa.Column("human_reviewed_by_id", sa.String(length=36), nullable=True),
            sa.Column("human_reviewed_role", sa.String(length=32), nullable=True),
            sa.Column("human_review_note", sa.Text(), nullable=True),
            sa.Column("human_reviewed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["approved_brief_version_id"], ["brief_versions.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_acceptance_criteria_project_id", "r3_acceptance_criteria", ["project_id"])
        op.create_index("ix_r3_doneproof_criteria_proj", "r3_acceptance_criteria", ["project_id", "approved_brief_version_id"])

    if "r3_delivery_evidences" not in existing_tables:
        op.create_table(
            "r3_delivery_evidences",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("criterion_id", sa.String(length=36), nullable=True),
            sa.Column("submitted_by_id", sa.String(length=36), nullable=False),
            sa.Column("evidence_type", sa.String(length=32), nullable=False),
            sa.Column("target_url", sa.String(length=1024), nullable=True),
            sa.Column("filename", sa.String(length=255), nullable=True),
            sa.Column("file_sha256", sa.String(length=64), nullable=True),
            sa.Column("extracted_text", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["criterion_id"], ["r3_acceptance_criteria.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["submitted_by_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_delivery_evidences_project_id", "r3_delivery_evidences", ["project_id"])

    if "r3_verification_runs" not in existing_tables:
        op.create_table(
            "r3_verification_runs",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("approved_brief_version_id", sa.String(length=36), nullable=False),
            sa.Column("brief_content_hash", sa.String(length=64), nullable=False),
            sa.Column("triggered_by_id", sa.String(length=36), nullable=False),
            sa.Column("target_url", sa.String(length=1024), nullable=True),
            sa.Column("worker_mode", sa.String(length=40), nullable=False),
            sa.Column("overall_status", sa.String(length=32), nullable=False),
            sa.Column("passed_count", sa.Integer(), nullable=False),
            sa.Column("failed_count", sa.Integer(), nullable=False),
            sa.Column("unavailable_count", sa.Integer(), nullable=False),
            sa.Column("summary_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["approved_brief_version_id"], ["brief_versions.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["triggered_by_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_verification_runs_project_id", "r3_verification_runs", ["project_id"])

    if "r3_verification_results" not in existing_tables:
        op.create_table(
            "r3_verification_results",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("run_id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("criterion_id", sa.String(length=36), nullable=False),
            sa.Column("criterion_version", sa.Integer(), nullable=False),
            sa.Column("evidence_id", sa.String(length=36), nullable=True),
            sa.Column("evidence_sha256", sa.String(length=64), nullable=True),
            sa.Column("check_type", sa.String(length=40), nullable=False),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("http_status", sa.Integer(), nullable=True),
            sa.Column("evidence_summary", sa.Text(), nullable=False),
            sa.Column("dom_excerpt", sa.Text(), nullable=True),
            sa.Column("screenshot_sha256", sa.String(length=64), nullable=True),
            sa.Column("nli_label", sa.String(length=32), nullable=True),
            sa.Column("nli_score", sa.Float(), nullable=True),
            sa.Column("checks_json", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["run_id"], ["r3_verification_runs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["criterion_id"], ["r3_acceptance_criteria.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["evidence_id"], ["r3_delivery_evidences.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_verification_results_run_id", "r3_verification_results", ["run_id"])
        op.create_index("ix_r3_verification_results_criterion_id", "r3_verification_results", ["criterion_id"])

    if "r3_acceptance_waivers" not in existing_tables:
        op.create_table(
            "r3_acceptance_waivers",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("criterion_id", sa.String(length=36), nullable=False),
            sa.Column("criterion_version", sa.Integer(), nullable=False),
            sa.Column("approved_brief_version_id", sa.String(length=36), nullable=False),
            sa.Column("verification_run_id", sa.String(length=36), nullable=False),
            sa.Column("evidence_sha256", sa.String(length=64), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("proposed_by_id", sa.String(length=36), nullable=False),
            sa.Column("proposed_by_role", sa.String(length=32), nullable=False),
            sa.Column("freelancer_approved", sa.Boolean(), nullable=False),
            sa.Column("customer_approved", sa.Boolean(), nullable=False),
            sa.Column("freelancer_approved_by_id", sa.String(length=36), nullable=True),
            sa.Column("customer_approved_by_id", sa.String(length=36), nullable=True),
            sa.Column("status", sa.String(length=32), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["criterion_id"], ["r3_acceptance_criteria.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["approved_brief_version_id"], ["brief_versions.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["verification_run_id"], ["r3_verification_runs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["proposed_by_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_acceptance_waivers_project_id", "r3_acceptance_waivers", ["project_id"])
        op.create_index("ix_r3_acceptance_waivers_criterion_id", "r3_acceptance_waivers", ["criterion_id"])

    if "r3_project_acceptances" not in existing_tables:
        op.create_table(
            "r3_project_acceptances",
            sa.Column("id", sa.String(length=36), nullable=False),
            sa.Column("project_id", sa.String(length=36), nullable=False),
            sa.Column("approved_brief_version_id", sa.String(length=36), nullable=False),
            sa.Column("brief_content_hash", sa.String(length=64), nullable=False),
            sa.Column("verification_run_id", sa.String(length=36), nullable=False),
            sa.Column("accepted_by_customer_id", sa.String(length=36), nullable=False),
            sa.Column("customer_decision", sa.String(length=32), nullable=False),
            sa.Column("decision_note", sa.Text(), nullable=False),
            sa.Column("criteria_snapshot_json", sa.JSON(), nullable=False),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["approved_brief_version_id"], ["brief_versions.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["verification_run_id"], ["r3_verification_runs.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["accepted_by_customer_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_r3_project_acceptances_project_id", "r3_project_acceptances", ["project_id"])

    if "passcode_hash" not in inv_cols:
        op.add_column("invitations", sa.Column("passcode_hash", sa.String(length=128), nullable=True))
    if "passcode_attempts" not in inv_cols:
        op.add_column("invitations", sa.Column("passcode_attempts", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("invitations", "passcode_attempts")
    op.drop_column("invitations", "passcode_hash")
    op.drop_table("r3_project_acceptances")
    op.drop_table("r3_acceptance_waivers")
    op.drop_table("r3_verification_results")
    op.drop_table("r3_verification_runs")
    op.drop_table("r3_delivery_evidences")
    op.drop_table("r3_acceptance_criteria")
    op.drop_table("r3_simulation_task_overrides")
    op.drop_table("r3_scope_simulations")
    op.drop_table("r3_cross_document_conflicts")
    op.drop_table("r3_graph_edges")
    op.drop_table("r3_graph_nodes")
