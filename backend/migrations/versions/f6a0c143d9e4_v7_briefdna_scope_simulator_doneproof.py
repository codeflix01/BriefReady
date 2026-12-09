"""v7 briefdna knowledge graph, scope simulator & doneproof delivery verification

Revision ID: f6a0c143d9e4
Revises: e5f9b032c8d3
Create Date: 2026-12-10 00:08:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f6a0c143d9e4"
down_revision: Union[str, Sequence[str], None] = "e5f9b032c8d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "graph_nodes",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("node_type", sa.String(length=40), nullable=False),
        sa.Column("canonical_key", sa.String(length=160), nullable=False),
        sa.Column("label", sa.String(length=240), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="active"),
        sa.Column("entity_ref_type", sa.String(length=48), nullable=True),
        sa.Column("entity_ref_id", sa.String(length=64), nullable=True),
        sa.Column("source_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("verification_state", sa.String(length=24), nullable=False, server_default="proposed"),
        sa.Column("visibility", sa.String(length=24), nullable=False, server_default="shared"),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "canonical_key", name="uq_graph_node_proj_key"),
    )
    op.create_index("ix_graph_nodes_project_id", "graph_nodes", ["project_id"])
    op.create_index("ix_graph_nodes_node_type", "graph_nodes", ["node_type"])
    op.create_index("ix_graph_nodes_entity_ref_id", "graph_nodes", ["entity_ref_id"])
    op.create_index("ix_graph_nodes_proj_type", "graph_nodes", ["project_id", "node_type"])

    op.create_table(
        "graph_edges",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_node_id", sa.String(length=36), sa.ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_node_id", sa.String(length=36), sa.ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relation_type", sa.String(length=32), nullable=False),
        sa.Column("weight", sa.Float(), nullable=False, server_default="1.0"),
        sa.Column("verification_state", sa.String(length=24), nullable=False, server_default="verified"),
        sa.Column("provenance", sa.String(length=64), nullable=False, server_default="deterministic_sync"),
        sa.Column("evidence_quote", sa.Text(), nullable=True),
        sa.Column("visibility", sa.String(length=24), nullable=False, server_default="shared"),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("project_id", "source_node_id", "target_node_id", "relation_type", name="uq_graph_edge_unique"),
    )
    op.create_index("ix_graph_edges_project_id", "graph_edges", ["project_id"])
    op.create_index("ix_graph_edges_source_node_id", "graph_edges", ["source_node_id"])
    op.create_index("ix_graph_edges_target_node_id", "graph_edges", ["target_node_id"])
    op.create_index("ix_graph_edges_proj_rel", "graph_edges", ["project_id", "relation_type"])

    op.create_table(
        "cross_document_conflicts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("original_requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("original_source_id", sa.String(length=36), sa.ForeignKey("source_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("new_source_id", sa.String(length=36), sa.ForeignKey("source_documents.id", ondelete="SET NULL"), nullable=True),
        sa.Column("conflict_type", sa.String(length=48), nullable=False, server_default="direct_contradiction"),
        sa.Column("severity", sa.String(length=16), nullable=False, server_default="high"),
        sa.Column("original_quote", sa.Text(), nullable=False, server_default=""),
        sa.Column("new_quote", sa.Text(), nullable=False, server_default=""),
        sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
        sa.Column("nli_label", sa.String(length=32), nullable=False, server_default="neutral"),
        sa.Column("nli_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("affected_deliverables_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("resolution_options_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("resolved_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_cross_doc_conflicts_project_id", "cross_document_conflicts", ["project_id"])
    op.create_index("ix_cross_doc_conflicts_proj_status", "cross_document_conflicts", ["project_id", "status"])

    op.create_table(
        "scope_simulations",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_role", sa.String(length=32), nullable=False, server_default="freelancer"),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("change_prompt", sa.Text(), nullable=False),
        sa.Column("baseline_brief_id", sa.String(length=36), sa.ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("baseline_brief_hash", sa.String(length=64), nullable=True),
        sa.Column("baseline_task_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="saved"),
        sa.Column("is_stale", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("stale_reason", sa.String(length=240), nullable=True),
        sa.Column("hourly_rate_str", sa.String(length=32), nullable=True),
        sa.Column("hours_per_day_str", sa.String(length=16), nullable=False, server_default="6.0"),
        sa.Column("working_days_per_week", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("baseline_budget_str", sa.String(length=32), nullable=True),
        sa.Column("parsed_changes_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("snapshot_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("assumptions_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("calculation_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("impact_explanation", sa.Text(), nullable=False, server_default=""),
        sa.Column("explanation_mode", sa.String(length=48), nullable=False, server_default="deterministic_fallback"),
        sa.Column("resulting_change_request_id", sa.String(length=36), sa.ForeignKey("change_requests.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_scope_simulations_project_id", "scope_simulations", ["project_id"])
    op.create_index("ix_scope_simulations_proj_status", "scope_simulations", ["project_id", "status"])

    op.create_table(
        "simulation_task_overrides",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("simulation_id", sa.String(length=36), sa.ForeignKey("scope_simulations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("operation", sa.String(length=24), nullable=False, server_default="add"),
        sa.Column("target_task_id", sa.String(length=36), nullable=True),
        sa.Column("task_key", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("effort_hours_str", sa.String(length=24), nullable=True),
        sa.Column("duration_days_str", sa.String(length=24), nullable=True),
        sa.Column("extra_cost_str", sa.String(length=24), nullable=False, server_default="0.00"),
        sa.Column("depends_on_keys_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("linked_requirement_id", sa.String(length=36), nullable=True),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_simulation_task_overrides_simulation_id", "simulation_task_overrides", ["simulation_id"])

    op.create_table(
        "acceptance_criteria",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brief_version_id", sa.String(length=36), sa.ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("criterion_code", sa.String(length=24), nullable=False, server_default="AC-001"),
        sa.Column("title", sa.String(length=220), nullable=False),
        sa.Column("expected_behavior", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=40), nullable=False, server_default="functionally_testable"),
        sa.Column("verification_method", sa.String(length=32), nullable=False, server_default="semantic_nli"),
        sa.Column("required_evidence", sa.Text(), nullable=False, server_default=""),
        sa.Column("structured_spec_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("is_approved_baseline", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_proposal", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_acceptance_criteria_project_id", "acceptance_criteria", ["project_id"])

    op.create_table(
        "delivery_evidence",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("uploaded_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("uploaded_by_role", sa.String(length=32), nullable=False, server_default="freelancer"),
        sa.Column("evidence_type", sa.String(length=32), nullable=False, server_default="text"),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("source_url", sa.String(length=2048), nullable=True),
        sa.Column("content_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("mime_type", sa.String(length=120), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("linked_requirement_ids_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("linked_criterion_ids_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("processing_status", sa.String(length=32), nullable=False, server_default="ok"),
        sa.Column("extraction_warnings_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_delivery_evidence_project_id", "delivery_evidence", ["project_id"])

    op.create_table(
        "verification_runs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brief_version_id", sa.String(length=36), sa.ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("triggered_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("target_url", sa.String(length=2048), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="completed"),
        sa.Column("browser_engine_used", sa.String(length=48), nullable=False, server_default="semantic_only"),
        sa.Column("summary_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("limitations_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_verification_runs_project_id", "verification_runs", ["project_id"])

    op.create_table(
        "verification_results",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("run_id", sa.String(length=36), sa.ForeignKey("verification_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("criterion_id", sa.String(length=36), sa.ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requirement_id", sa.String(length=36), sa.ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="insufficient_evidence"),
        sa.Column("verification_method", sa.String(length=32), nullable=False, server_default="semantic_nli"),
        sa.Column("supporting_evidence_ids_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("observed_result", sa.Text(), nullable=False, server_default=""),
        sa.Column("expected_condition", sa.Text(), nullable=False, server_default=""),
        sa.Column("explanation", sa.Text(), nullable=False, server_default=""),
        sa.Column("limitations", sa.Text(), nullable=False, server_default=""),
        sa.Column("corrective_action", sa.Text(), nullable=False, server_default=""),
        sa.Column("browser_checks_json", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("nli_label", sa.String(length=32), nullable=True),
        sa.Column("nli_confidence", sa.Float(), nullable=False, server_default="0.0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_verification_results_run_id", "verification_results", ["run_id"])
    op.create_index("ix_verification_results_project_id", "verification_results", ["project_id"])
    op.create_index("ix_verification_results_criterion_id", "verification_results", ["criterion_id"])
    op.create_index("ix_verification_results_run_status", "verification_results", ["run_id", "status"])

    op.create_table(
        "project_acceptances",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("project_id", sa.String(length=36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("brief_version_id", sa.String(length=36), sa.ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True),
        sa.Column("verification_run_id", sa.String(length=36), sa.ForeignKey("verification_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("accepted_by_id", sa.String(length=36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("accepted_by_role", sa.String(length=32), nullable=False),
        sa.Column("accepted_by_name", sa.String(length=180), nullable=False),
        sa.Column("decision", sa.String(length=32), nullable=False, server_default="accepted"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("unverified_acknowledged", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("content_hash", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_project_acceptances_project_id", "project_acceptances", ["project_id"])


def downgrade() -> None:
    op.drop_table("project_acceptances")
    op.drop_table("verification_results")
    op.drop_table("verification_runs")
    op.drop_table("delivery_evidence")
    op.drop_table("acceptance_criteria")
    op.drop_table("simulation_task_overrides")
    op.drop_table("scope_simulations")
    op.drop_table("cross_document_conflicts")
    op.drop_table("graph_edges")
    op.drop_table("graph_nodes")
