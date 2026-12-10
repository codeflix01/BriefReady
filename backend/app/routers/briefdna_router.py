"""BriefDNA Router — Living Project Knowledge Graph, GraphRAG & Cross-Document Conflict APIs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.briefdna_engine import (
    detect_cross_document_conflicts,
    get_requirement_evolution,
    query_briefdna_with_graphrag,
    sync_project_graph,
)
from app.database import get_db
from app.models.entities import (
    CrossDocumentConflict,
    GraphEdge,
    GraphNode,
    SourceDocument,
    User,
)
from app.security.auth import get_current_user, log_audit, require_project_membership

router = APIRouter(prefix="/api", tags=["BriefDNA (Knowledge Graph & GraphRAG)"])


class BriefDNAQueryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1500)
    max_depth: int = Field(default=2, ge=1, le=3)


class ConflictResolveRequest(BaseModel):
    resolution: str = Field(..., pattern="^(resolved_keep_original|resolved_accept_new|resolved_merged|dismissed)$")
    note: str = Field(default="", max_length=1500)


def _serialize_conflict(c: CrossDocumentConflict) -> dict:
    return {
        "id": c.id,
        "project_id": c.project_id,
        "original_requirement_id": c.original_requirement_id,
        "original_source_id": c.original_source_id,
        "new_source_id": c.new_source_id,
        "conflict_type": c.conflict_type,
        "severity": c.severity,
        "original_quote": c.original_quote,
        "new_quote": c.new_quote,
        "explanation": c.explanation,
        "nli_label": c.nli_label,
        "nli_confidence": c.nli_confidence,
        "affected_deliverables": c.affected_deliverables_json or [],
        "resolution_options": c.resolution_options_json or [],
        "status": c.status,
        "resolution_note": c.resolution_note,
        "resolved_at": c.resolved_at.isoformat() if c.resolved_at else None,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@router.get("/projects/{project_id}/briefdna")
def get_briefdna_graph(
    project_id: str,
    node_type: Optional[str] = Query(default=None),
    conflicts_only: bool = Query(default=False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    allowed_vis = ["shared", "freelancer_only"] if member.role == "freelancer" else ["shared"]

    node_count = db.query(GraphNode).filter(GraphNode.project_id == project.id).count()
    if node_count == 0:
        sync_project_graph(db, project.id)

    nodes_q = db.query(GraphNode).filter(GraphNode.project_id == project.id, GraphNode.visibility.in_(allowed_vis))
    all_nodes = nodes_q.all()
    all_edges = (
        db.query(GraphEdge)
        .filter(GraphEdge.project_id == project.id, GraphEdge.visibility.in_(allowed_vis))
        .all()
    )

    if conflicts_only:
        conflict_ids = {n.id for n in all_nodes if n.node_type == "conflict"}
        incident_ids = set(conflict_ids)
        for e in all_edges:
            if e.source_node_id in conflict_ids or e.target_node_id in conflict_ids or e.relation_type in {"CONTRADICTS", "EXCLUDES"}:
                incident_ids.add(e.source_node_id)
                incident_ids.add(e.target_node_id)
        filtered_nodes = [n for n in all_nodes if n.id in incident_ids]
    elif node_type:
        wanted = {t.strip() for t in node_type.split(",") if t.strip()}
        filtered_nodes = [n for n in all_nodes if n.node_type in wanted]
    else:
        filtered_nodes = all_nodes

    visible_ids = {n.id for n in filtered_nodes}
    filtered_edges = [e for e in all_edges if e.source_node_id in visible_ids and e.target_node_id in visible_ids]

    conflicts = (
        db.query(CrossDocumentConflict)
        .filter(CrossDocumentConflict.project_id == project.id)
        .order_by(CrossDocumentConflict.created_at.desc())
        .all()
    )
    if member.role != "freelancer":
        private_src_ids = {
            s.id
            for s in db.query(SourceDocument)
            .filter(SourceDocument.project_id == project.id, SourceDocument.visibility != "shared")
            .all()
        }
        conflicts = [
            c
            for c in conflicts
            if c.new_source_id not in private_src_ids and c.original_source_id not in private_src_ids
        ]

    type_counts: dict[str, int] = {}
    for n in all_nodes:
        type_counts[n.node_type] = type_counts.get(n.node_type, 0) + 1

    return {
        "project_id": project.id,
        "viewer_role": member.role,
        "stats": {
            "total_nodes": len(all_nodes),
            "total_edges": len(all_edges),
            "open_conflicts": sum(1 for c in conflicts if c.status == "open"),
            "type_counts": type_counts,
        },
        "nodes": [
            {
                "id": n.id,
                "canonical_key": n.canonical_key,
                "node_type": n.node_type,
                "label": n.label,
                "summary": n.summary,
                "status": n.status,
                "entity_ref_type": n.entity_ref_type,
                "entity_ref_id": n.entity_ref_id,
                "source_version": n.source_version,
                "verification_state": n.verification_state,
                "visibility": n.visibility,
                "metadata": n.metadata_json or {},
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in filtered_nodes
        ],
        "edges": [
            {
                "id": e.id,
                "source_node_id": e.source_node_id,
                "target_node_id": e.target_node_id,
                "relation_type": e.relation_type,
                "weight": e.weight,
                "verification_state": e.verification_state,
                "provenance": e.provenance,
                "evidence_quote": e.evidence_quote,
                "metadata": e.metadata_json or {},
            }
            for e in filtered_edges
        ],
        "conflicts": [_serialize_conflict(c) for c in conflicts],
    }


@router.post("/projects/{project_id}/briefdna/sync")
def trigger_briefdna_sync(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    stats = sync_project_graph(db, project.id)
    # Also scan any multi-source documents for cross-document conflicts
    sources = (
        db.query(SourceDocument)
        .filter(SourceDocument.project_id == project.id)
        .order_by(SourceDocument.created_at.asc())
        .all()
    )
    new_conflicts = 0
    for src in sources[1:]:
        try:
            found = detect_cross_document_conflicts(db, project.id, src)
            new_conflicts += len(found)
        except Exception:
            db.rollback()
    log_audit(db, "briefdna_synced", "graph", project.id, project_id=project.id, user_id=current_user.id, details={**stats, "new_conflicts": new_conflicts})
    db.commit()
    return {"ok": True, **stats, "new_conflicts_detected": new_conflicts}


@router.post("/projects/{project_id}/briefdna/query")
async def query_briefdna(
    project_id: str,
    payload: BriefDNAQueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    return await query_briefdna_with_graphrag(db, project, payload.query, viewer_role=member.role, max_depth=payload.max_depth)


@router.get("/projects/{project_id}/briefdna/requirements/{requirement_id}/evolution")
def requirement_evolution(
    project_id: str,
    requirement_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    data = get_requirement_evolution(db, project.id, requirement_id, viewer_role=member.role)
    if not data:
        raise HTTPException(status_code=404, detail="Requirement not found in this project.")
    return data


@router.post("/projects/{project_id}/briefdna/conflicts/{conflict_id}/resolve")
def resolve_cross_doc_conflict(
    project_id: str,
    conflict_id: str,
    payload: ConflictResolveRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    conflict = (
        db.query(CrossDocumentConflict)
        .filter(CrossDocumentConflict.id == conflict_id, CrossDocumentConflict.project_id == project.id)
        .first()
    )
    if not conflict:
        raise HTTPException(status_code=404, detail="Cross-document conflict not found.")
    conflict.status = payload.resolution
    conflict.resolution_note = payload.note.strip() or None
    conflict.resolved_by_id = current_user.id
    conflict.resolved_at = datetime.now(timezone.utc)
    log_audit(
        db, "cross_doc_conflict_resolved", "cross_document_conflict", conflict.id,
        project_id=project.id, user_id=current_user.id,
        details={"resolution": payload.resolution},
    )
    db.commit()
    sync_project_graph(db, project.id)
    return _serialize_conflict(conflict)
