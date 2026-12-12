"""BriefDNA Router: Living Project Knowledge Graph, GraphRAG queries, and Cross-Document Conflict resolution."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.briefdna_engine import (
    build_or_refresh_briefdna,
    graph_rag_retrieve,
    resolve_cross_conflict,
    serialize_briefdna_for_viewer,
)
from app.database import get_db
from app.models.entities import GraphNode, User
from app.security.auth import get_current_user, log_audit, require_project_membership

router = APIRouter(prefix="/api", tags=["BriefDNA"])


class GraphQueryRequest(BaseModel):
    query: str = Field(min_length=2, max_length=600)
    top_k: int = Field(default=8, ge=1, le=25)


class ConflictResolutionRequest(BaseModel):
    action: str = Field(pattern="^(resolve|dismiss)$")
    note: str = Field(min_length=2, max_length=1000)


@router.get("/projects/{project_id}/briefdna")
def get_briefdna(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    has_nodes = db.query(GraphNode.id).filter(GraphNode.project_id == project.id).first() is not None
    if not has_nodes:
        build_or_refresh_briefdna(db, project)
        db.commit()
    return serialize_briefdna_for_viewer(db, project, member.role)


@router.post("/projects/{project_id}/briefdna/rebuild")
def rebuild_briefdna(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    summary = build_or_refresh_briefdna(db, project)
    log_audit(db, "briefdna_rebuilt", "project", project.id, project_id=project.id, user_id=current_user.id, details=summary)
    db.commit()
    payload = serialize_briefdna_for_viewer(db, project, member.role)
    payload["rebuild_summary"] = summary
    return payload


@router.post("/projects/{project_id}/briefdna/query")
def query_briefdna_graphrag(
    project_id: str,
    payload: GraphQueryRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    has_nodes = db.query(GraphNode.id).filter(GraphNode.project_id == project.id).first() is not None
    if not has_nodes:
        build_or_refresh_briefdna(db, project)
        db.commit()
    return graph_rag_retrieve(db, project.id, payload.query, viewer_role=member.role, top_k=payload.top_k)


@router.post("/projects/{project_id}/briefdna/conflicts/{conflict_id}/resolve")
def resolve_briefdna_conflict(
    project_id: str,
    conflict_id: str,
    payload: ConflictResolutionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    cf = resolve_cross_conflict(db, project, conflict_id, payload.action, payload.note, current_user)
    return {
        "id": cf.id,
        "status": cf.status,
        "resolution_note": cf.resolution_note,
        "resolved_at": cf.resolved_at.isoformat() if cf.resolved_at else None,
    }
