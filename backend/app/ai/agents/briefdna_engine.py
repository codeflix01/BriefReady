"""BriefDNA — Living Project Knowledge Graph, Genuine GraphRAG & Cross-Document Intelligence.

- Persists typed nodes & relationships in PostgreSQL/SQLite (`graph_nodes`, `graph_edges`).
- Enforces project isolation & role-based visibility BEFORE retrieval or graph traversal.
- Never silently overwrites approved requirements or mutually approved brief versions.
- Uses genuine 384d neural embeddings (`embedding_engine`) + neural NLI (`nli_engine`) + deterministic numeric comparison.
"""

from __future__ import annotations

import re
from collections import deque
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.providers.llm_provider import llm_provider
from app.ai.retrieval.rag_engine import cosine_sim
from app.models.entities import (
    AcceptanceCriterion,
    AlignmentFinding,
    AlignmentResolution,
    AlignmentRun,
    BriefVersion,
    ChangeRequest,
    ClarificationAnswer,
    ClarificationQuestion,
    CrossDocumentConflict,
    DeliveryEvidence,
    GraphEdge,
    GraphNode,
    Milestone,
    PerspectiveSubmission,
    Project,
    Requirement,
    RequirementEvidence,
    SourceDocument,
    Task,
    TaskDependency,
    VerificationResult,
)


RELATION_WEIGHTS: dict[str, float] = {
    "CONTRADICTS": 1.35,
    "EXCLUDES": 1.30,
    "SUPPORTED_BY": 1.25,
    "APPROVED_IN": 1.25,
    "VERIFIED_BY": 1.25,
    "RESOLVES": 1.20,
    "DEPENDS_ON": 1.15,
    "AFFECTS": 1.15,
    "CLARIFIES": 1.10,
    "IMPLEMENTED_BY": 1.10,
    "EXTRACTED_FROM": 1.05,
    "SUPERSEDES": 1.05,
    "RELATES_TO": 0.90,
}

VERIFICATION_WEIGHTS: dict[str, float] = {
    "human_approved": 1.20,
    "verified": 1.08,
    "proposed": 0.92,
}


def _tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]{2,}", (text or "").lower())}


def _upsert_node(
    db: Session,
    node_cache: dict[str, GraphNode],
    project_id: str,
    canonical_key: str,
    node_type: str,
    label: str,
    summary: str = "",
    status: str = "active",
    entity_ref_type: Optional[str] = None,
    entity_ref_id: Optional[str] = None,
    source_version: int = 1,
    verification_state: str = "verified",
    visibility: str = "shared",
    metadata: Optional[dict[str, Any]] = None,
) -> GraphNode:
    node = node_cache.get(canonical_key)
    if node is None:
        node = GraphNode(
            project_id=project_id,
            canonical_key=canonical_key,
            node_type=node_type,
            label=label[:240],
            summary=summary or "",
            status=status[:40],
            entity_ref_type=entity_ref_type,
            entity_ref_id=entity_ref_id,
            source_version=source_version,
            verification_state=verification_state,
            visibility=visibility,
            metadata_json=metadata or {},
        )
        db.add(node)
        db.flush()
        node_cache[canonical_key] = node
    else:
        node.node_type = node_type
        node.label = label[:240]
        node.summary = summary or ""
        node.status = status[:40]
        node.entity_ref_type = entity_ref_type
        node.entity_ref_id = entity_ref_id
        node.source_version = source_version
        node.verification_state = verification_state
        node.visibility = visibility
        node.metadata_json = metadata or {}
    return node


def _upsert_edge(
    db: Session,
    edge_cache: dict[tuple[str, str, str], GraphEdge],
    project_id: str,
    src_node: GraphNode,
    tgt_node: GraphNode,
    relation_type: str,
    weight: float = 1.0,
    verification_state: str = "verified",
    provenance: str = "deterministic_sync",
    evidence_quote: Optional[str] = None,
    visibility: str = "shared",
    metadata: Optional[dict[str, Any]] = None,
) -> GraphEdge:
    key = (src_node.id, tgt_node.id, relation_type)
    eff_vis = "freelancer_only" if (src_node.visibility == "freelancer_only" or tgt_node.visibility == "freelancer_only" or visibility == "freelancer_only") else "shared"
    edge = edge_cache.get(key)
    if edge is None:
        edge = GraphEdge(
            project_id=project_id,
            source_node_id=src_node.id,
            target_node_id=tgt_node.id,
            relation_type=relation_type,
            weight=weight,
            verification_state=verification_state,
            provenance=provenance,
            evidence_quote=evidence_quote,
            visibility=eff_vis,
            metadata_json=metadata or {},
        )
        db.add(edge)
        edge_cache[key] = edge
    else:
        edge.weight = weight
        edge.verification_state = verification_state
        edge.provenance = provenance
        edge.evidence_quote = evidence_quote or edge.evidence_quote
        edge.visibility = eff_vis
        if metadata:
            edge.metadata_json = metadata
    return edge


def sync_project_graph(db: Session, project_id: str) -> dict[str, Any]:
    """Synchronize the persistent PostgreSQL BriefDNA Knowledge Graph from live project records."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        return {"nodes_count": 0, "edges_count": 0}

    existing_nodes = db.query(GraphNode).filter(GraphNode.project_id == project_id).all()
    existing_edges = db.query(GraphEdge).filter(GraphEdge.project_id == project_id).all()
    node_cache: dict[str, GraphNode] = {n.canonical_key: n for n in existing_nodes}
    edge_cache: dict[tuple[str, str, str], GraphEdge] = {
        (e.source_node_id, e.target_node_id, e.relation_type): e for e in existing_edges
    }
    active_keys: set[str] = set()

    # 1. Project root node
    p_key = f"project:{project.id}"
    active_keys.add(p_key)
    p_node = _upsert_node(
        db, node_cache, project_id, p_key, "project", project.title,
        summary=f"Category: {project.category} · Status: {project.status} · Readiness: {project.readiness_score}%",
        status=project.status, entity_ref_type="project", entity_ref_id=project.id,
        verification_state="human_approved" if project.status in {"approved", "active", "completed"} else "verified",
        metadata={"category": project.category, "readiness_score": project.readiness_score, "expected_delivery": project.expected_delivery},
    )

    # 2. Source documents
    sources = db.query(SourceDocument).filter(SourceDocument.project_id == project_id).order_by(SourceDocument.created_at.asc()).all()
    source_nodes_by_id: dict[str, GraphNode] = {}
    source_nodes_by_code: dict[str, GraphNode] = {}
    for idx, src in enumerate(sources, start=1):
        s_key = f"source:{src.id}"
        active_keys.add(s_key)
        sn = _upsert_node(
            db, node_cache, project_id, s_key, "source_document", f"{src.source_code}: {src.title}",
            summary=(src.content_text or "")[:360],
            status=src.extraction_status, entity_ref_type="source_document", entity_ref_id=src.id,
            source_version=idx, verification_state="verified" if src.extraction_status != "error" else "proposed",
            visibility=src.visibility or "shared",
            metadata={"source_code": src.source_code, "source_type": src.source_type, "filename": src.filename, "page_count": src.page_count},
        )
        source_nodes_by_id[src.id] = sn
        source_nodes_by_code[src.source_code] = sn
        _upsert_edge(db, edge_cache, project_id, sn, p_node, "RELATES_TO", weight=0.9, provenance="source_ingestion", visibility=sn.visibility)

    # 3. Requirements, exact source quotes, deliverables & exclusions
    reqs = db.query(Requirement).filter(Requirement.project_id == project_id).order_by(Requirement.req_code.asc()).all()
    req_nodes_by_id: dict[str, GraphNode] = {}
    req_nodes_by_code: dict[str, GraphNode] = {}
    for r in reqs:
        r_key = f"req:{r.id}"
        active_keys.add(r_key)
        v_state = "human_approved" if r.human_corrected else ("verified" if r.semantic_support == "supported" else "proposed")
        rn = _upsert_node(
            db, node_cache, project_id, r_key, "requirement", f"{r.req_code}: {r.title}",
            summary=r.description or "",
            status=r.status, entity_ref_type="requirement", entity_ref_id=r.id,
            verification_state=v_state,
            metadata={
                "req_code": r.req_code, "requirement_type": r.requirement_type, "category": r.category,
                "priority": r.priority, "semantic_support": r.semantic_support, "verification_label": r.verification_label,
                "uncertainty_reason": r.uncertainty_reason, "provenance": r.provenance,
            },
        )
        req_nodes_by_id[r.id] = rn
        req_nodes_by_code[r.req_code] = rn
        if r.requirement_type == "negative_constraint":
            _upsert_edge(db, edge_cache, project_id, p_node, rn, "EXCLUDES", weight=1.3, verification_state=v_state, provenance="evidencetrace")
        else:
            _upsert_edge(db, edge_cache, project_id, rn, p_node, "RELATES_TO", weight=1.0, verification_state=v_state, provenance="evidencetrace")

        # Confirmed deliverables become explicit deliverable nodes
        if r.status == "confirmed" and r.requirement_type != "negative_constraint":
            d_key = f"deliverable:{r.id}"
            active_keys.add(d_key)
            dn = _upsert_node(
                db, node_cache, project_id, d_key, "deliverable", f"Deliverable · {r.title}",
                summary=r.description or "", status="confirmed", entity_ref_type="requirement", entity_ref_id=r.id,
                verification_state=v_state, metadata={"req_code": r.req_code},
            )
            _upsert_edge(db, edge_cache, project_id, dn, rn, "SUPPORTED_BY", weight=1.2, verification_state=v_state, provenance="evidencetrace")

        # Exact evidence quote nodes
        for ev in r.evidences:
            q_key = f"quote:{ev.id}"
            active_keys.add(q_key)
            src_node = source_nodes_by_id.get(ev.source_id or "") or source_nodes_by_code.get(ev.source_code)
            q_vis = src_node.visibility if src_node else "shared"
            qn = _upsert_node(
                db, node_cache, project_id, q_key, "source_quote", f"Quote ({ev.source_code} p.{ev.page_number})",
                summary=ev.source_quote or "", status="verified" if ev.exact_match_verified else "unverified",
                entity_ref_type="requirement_evidence", entity_ref_id=ev.id,
                verification_state="verified" if ev.exact_match_verified else "proposed",
                visibility=q_vis,
                metadata={
                    "source_code": ev.source_code, "char_start": ev.char_start, "char_end": ev.char_end,
                    "page_number": ev.page_number, "exact_match_verified": ev.exact_match_verified,
                    "nli_label": ev.nli_label, "nli_confidence": ev.nli_confidence,
                },
            )
            _upsert_edge(
                db, edge_cache, project_id, rn, qn, "SUPPORTED_BY",
                weight=1.25 if ev.exact_match_verified else 0.85,
                verification_state="verified" if ev.exact_match_verified else "proposed",
                provenance="evidencetrace_nli", evidence_quote=ev.source_quote, visibility=q_vis,
            )
            if src_node:
                _upsert_edge(db, edge_cache, project_id, rn, src_node, "EXTRACTED_FROM", weight=1.05, provenance="evidencetrace", evidence_quote=ev.source_quote, visibility=q_vis)
                _upsert_edge(db, edge_cache, project_id, qn, src_node, "EXTRACTED_FROM", weight=1.05, provenance="evidencetrace", visibility=q_vis)

    # 4. Semantic deduplication / RELATES_TO links between highly similar requirements
    if len(reqs) >= 2:
        try:
            vecs = embedding_engine.embed_batch([f"{r.title}. {r.description}" for r in reqs])
            for i in range(len(reqs)):
                for j in range(i + 1, len(reqs)):
                    sim = cosine_sim(vecs[i], vecs[j])
                    if sim >= 0.86:
                        _upsert_edge(
                            db, edge_cache, project_id, req_nodes_by_id[reqs[i].id], req_nodes_by_id[reqs[j].id],
                            "RELATES_TO", weight=round(sim, 3), verification_state="proposed",
                            provenance="semantic_similarity", metadata={"cosine_similarity": round(sim, 3)},
                        )
        except Exception:
            pass

    # 5. Clarification questions & answers
    questions = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project_id).all()
    for q in questions:
        qk = f"question:{q.id}"
        active_keys.add(qk)
        qn = _upsert_node(
            db, node_cache, project_id, qk, "question", f"{q.question_code}: {q.question_text[:120]}",
            summary=q.reason or "", status=q.status, entity_ref_type="clarification_question", entity_ref_id=q.id,
            verification_state="verified" if q.status == "answered" else "proposed",
            metadata={"question_code": q.question_code, "priority": q.priority, "dimension": q.dimension},
        )
        linked_ids = set(q.related_requirement_ids or [])
        if q.requirement_id:
            linked_ids.add(q.requirement_id)
        for rid in linked_ids:
            rn = req_nodes_by_id.get(rid) or req_nodes_by_code.get(rid)
            if rn:
                _upsert_edge(db, edge_cache, project_id, qn, rn, "CLARIFIES", weight=1.1, provenance="clarityengine")
                if q.status == "open" and q.priority == "high":
                    _upsert_edge(db, edge_cache, project_id, rn, qn, "DEPENDS_ON", weight=1.15, provenance="clarityengine")
        for ans in q.answers:
            ak = f"answer:{ans.id}"
            active_keys.add(ak)
            an = _upsert_node(
                db, node_cache, project_id, ak, "answer", f"Answer ({ans.answered_by_role}): {ans.answer_text[:120]}",
                summary=ans.answer_text, status=ans.answer_type, entity_ref_type="clarification_answer", entity_ref_id=ans.id,
                verification_state="human_approved" if ans.answer_type not in {"not_sure", "decide_later"} else "proposed",
                metadata={"answer_type": ans.answer_type, "answered_by_role": ans.answered_by_role},
            )
            _upsert_edge(db, edge_cache, project_id, an, qn, "RESOLVES" if ans.answer_type not in {"not_sure", "decide_later"} else "CLARIFIES", weight=1.2, verification_state=an.verification_state, provenance="human_clarification", evidence_quote=ans.answer_text)

    # 6. AlignAI Expectations & Scope Mediator Resolutions (PRIVACY-SAFE: only after BOTH parties submitted!)
    latest_align_run = db.query(AlignmentRun).filter(AlignmentRun.project_id == project_id).order_by(AlignmentRun.created_at.desc()).first()
    if latest_align_run and latest_align_run.customer_submission_id and latest_align_run.freelancer_submission_id:
        for role_label, sub_id in [
            ("customer_expectation", latest_align_run.customer_submission_id),
            ("freelancer_expectation", latest_align_run.freelancer_submission_id),
        ]:
            sub = db.query(PerspectiveSubmission).filter(PerspectiveSubmission.id == sub_id, PerspectiveSubmission.status == "submitted").first()
            if sub:
                ek = f"expectation:{sub.id}"
                active_keys.add(ek)
                en = _upsert_node(
                    db, node_cache, project_id, ek, role_label, f"{sub.role.title()} Expectations v{sub.version_number}",
                    summary=sub.freeform_summary or "; ".join(f"{k}: {v}" for k, v in (sub.responses_json or {}).items() if v)[:360],
                    status="submitted", entity_ref_type="perspective_submission", entity_ref_id=sub.id,
                    source_version=sub.version_number, verification_state="verified",
                    metadata={"author_name": sub.author_name, "alignment_score": latest_align_run.alignment_score},
                )
                _upsert_edge(db, edge_cache, project_id, en, p_node, "RELATES_TO", weight=1.0, provenance="alignai")
        for finding in latest_align_run.findings:
            if finding.alignment_status in {"conflicting", "partially_aligned", "resolved"}:
                fk = f"align_finding:{finding.id}"
                active_keys.add(fk)
                fn = _upsert_node(
                    db, node_cache, project_id, fk, "conflict" if finding.alignment_status == "conflicting" else "decision",
                    f"AlignAI · {finding.topic_title}",
                    summary=finding.exact_difference or "", status=finding.alignment_status,
                    entity_ref_type="alignment_finding", entity_ref_id=finding.id,
                    verification_state="human_approved" if finding.alignment_status == "resolved" else "verified",
                    metadata={"disagreement_category": finding.disagreement_category, "impact_level": finding.impact_level},
                )
                if finding.requirement_id and finding.requirement_id in req_nodes_by_id:
                    rel = "CONTRADICTS" if finding.alignment_status == "conflicting" else "RELATES_TO"
                    _upsert_edge(db, edge_cache, project_id, fn, req_nodes_by_id[finding.requirement_id], rel, weight=1.3, provenance="alignai")
                for res in finding.resolutions:
                    if res.approval_status == "mutually_approved":
                        resk = f"decision:{res.id}"
                        active_keys.add(resk)
                        resn = _upsert_node(
                            db, node_cache, project_id, resk, "decision", f"Mutually Approved · {finding.topic_title}",
                            summary=res.proposed_text, status="mutually_approved",
                            entity_ref_type="alignment_resolution", entity_ref_id=res.id,
                            verification_state="human_approved",
                        )
                        _upsert_edge(db, edge_cache, project_id, resn, fn, "RESOLVES", weight=1.3, verification_state="human_approved", provenance="scope_mediator", evidence_quote=res.proposed_text)

    # 7. Brief versions & approval chain
    briefs = db.query(BriefVersion).filter(BriefVersion.project_id == project_id).order_by(BriefVersion.version_number.asc()).all()
    prev_brief_node: Optional[GraphNode] = None
    for b in briefs:
        bk = f"brief:{b.id}"
        active_keys.add(bk)
        roles = {a.user_role for a in b.approvals}
        is_mutual = "freelancer" in roles and "customer" in roles
        bn = _upsert_node(
            db, node_cache, project_id, bk, "brief_version", f"{b.label} ({'Mutually Approved' if is_mutual else b.status})",
            summary=(b.markdown_text or "")[:360],
            status="approved" if is_mutual else b.status, entity_ref_type="brief_version", entity_ref_id=b.id,
            source_version=b.version_number, verification_state="human_approved" if is_mutual else "proposed",
            metadata={"version_number": b.version_number, "content_hash": b.content_hash[:16], "approvals": list(roles)},
        )
        if prev_brief_node is not None:
            _upsert_edge(db, edge_cache, project_id, bn, prev_brief_node, "SUPERSEDES", weight=1.1, provenance="brief_versioning")
        if is_mutual:
            for r in reqs:
                if r.status == "confirmed" and r.id in req_nodes_by_id:
                    _upsert_edge(db, edge_cache, project_id, req_nodes_by_id[r.id], bn, "APPROVED_IN", weight=1.25, verification_state="human_approved", provenance="mutual_approval")
        prev_brief_node = bn

    # 8. Milestones, Tasks & Task Dependencies
    milestones = db.query(Milestone).filter(Milestone.project_id == project_id).order_by(Milestone.sequence_order.asc()).all()
    ms_nodes: dict[str, GraphNode] = {}
    for m in milestones:
        mk = f"milestone:{m.id}"
        active_keys.add(mk)
        mn = _upsert_node(
            db, node_cache, project_id, mk, "milestone", f"M{m.sequence_order}: {m.title}",
            summary=m.description or "", status=m.status, entity_ref_type="milestone", entity_ref_id=m.id,
            verification_state="verified", metadata={"sequence_order": m.sequence_order, "target_date": m.target_date},
        )
        ms_nodes[m.id] = mn
        _upsert_edge(db, edge_cache, project_id, mn, p_node, "RELATES_TO", weight=1.0, provenance="execution_plan")

    tasks = db.query(Task).filter(Task.project_id == project_id, Task.is_applicable.is_(True)).all()
    task_nodes: dict[str, GraphNode] = {}
    for t in tasks:
        tk = f"task:{t.id}"
        active_keys.add(tk)
        tn = _upsert_node(
            db, node_cache, project_id, tk, "task", t.title,
            summary=t.description or "", status=t.status, entity_ref_type="task", entity_ref_id=t.id,
            verification_state="verified", visibility="shared" if t.customer_visible else "freelancer_only",
            metadata={"weight": t.weight, "priority": t.priority, "estimated_effort": t.estimated_effort},
        )
        task_nodes[t.id] = tn
        if t.requirement_id and t.requirement_id in req_nodes_by_id:
            _upsert_edge(db, edge_cache, project_id, req_nodes_by_id[t.requirement_id], tn, "IMPLEMENTED_BY", weight=1.15, provenance="execution_plan")
        if t.milestone_id and t.milestone_id in ms_nodes:
            _upsert_edge(db, edge_cache, project_id, tn, ms_nodes[t.milestone_id], "RELATES_TO", weight=1.0, provenance="execution_plan")

    task_ids = list(task_nodes.keys())
    if task_ids:
        deps = db.query(TaskDependency).filter(TaskDependency.task_id.in_(task_ids)).all()
        for dep in deps:
            if dep.task_id in task_nodes and dep.depends_on_task_id in task_nodes:
                _upsert_edge(db, edge_cache, project_id, task_nodes[dep.task_id], task_nodes[dep.depends_on_task_id], "DEPENDS_ON", weight=1.2, provenance="task_dependency")

    # 9. Scope Change Requests
    changes = db.query(ChangeRequest).filter(ChangeRequest.project_id == project_id).all()
    for cr in changes:
        crk = f"change:{cr.id}"
        active_keys.add(crk)
        crn = _upsert_node(
            db, node_cache, project_id, crk, "scope_change", f"Change ({cr.status}): {cr.request_text[:100]}",
            summary=cr.impact_explanation or cr.request_text, status=cr.status,
            entity_ref_type="change_request", entity_ref_id=cr.id,
            verification_state="human_approved" if cr.status == "accepted" else "proposed",
            metadata={"classification": cr.classification, "requested_by_name": cr.requested_by_name},
        )
        _upsert_edge(db, edge_cache, project_id, crn, p_node, "AFFECTS", weight=1.15, provenance="change_request")
        for aff_deliv in (cr.affected_deliverables or []):
            for r in reqs:
                if r.title.lower() in str(aff_deliv).lower() or r.req_code.lower() in str(aff_deliv).lower():
                    _upsert_edge(db, edge_cache, project_id, crn, req_nodes_by_id[r.id], "AFFECTS", weight=1.2, provenance="change_request")

    # 10. Cross-Document Conflicts
    conflicts = db.query(CrossDocumentConflict).filter(CrossDocumentConflict.project_id == project_id).all()
    for cf in conflicts:
        cfk = f"conflict:{cf.id}"
        active_keys.add(cfk)
        cfn = _upsert_node(
            db, node_cache, project_id, cfk, "conflict", f"Conflict ({cf.conflict_type.replace('_', ' ')})",
            summary=cf.explanation, status=cf.status, entity_ref_type="cross_document_conflict", entity_ref_id=cf.id,
            verification_state="human_approved" if cf.status != "open" else "verified",
            metadata={"severity": cf.severity, "nli_label": cf.nli_label, "nli_confidence": cf.nli_confidence, "original_quote": cf.original_quote, "new_quote": cf.new_quote},
        )
        if cf.original_requirement_id and cf.original_requirement_id in req_nodes_by_id:
            _upsert_edge(db, edge_cache, project_id, cfn, req_nodes_by_id[cf.original_requirement_id], "CONTRADICTS", weight=1.35, provenance="cross_doc_nli", evidence_quote=cf.new_quote)
        if cf.new_source_id and cf.new_source_id in source_nodes_by_id:
            _upsert_edge(db, edge_cache, project_id, cfn, source_nodes_by_id[cf.new_source_id], "EXTRACTED_FROM", weight=1.1, provenance="cross_doc_nli")

    # 11. DoneProof Acceptance Criteria, Delivery Evidence & Verification Results
    criteria = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.project_id == project_id).all()
    crit_nodes: dict[str, GraphNode] = {}
    for ac in criteria:
        ack = f"criterion:{ac.id}"
        active_keys.add(ack)
        acn = _upsert_node(
            db, node_cache, project_id, ack, "acceptance_criterion", f"{ac.criterion_code}: {ac.title}",
            summary=ac.expected_behavior, status=ac.category, entity_ref_type="acceptance_criterion", entity_ref_id=ac.id,
            verification_state="human_approved" if ac.is_approved_baseline else "proposed",
            metadata={"verification_method": ac.verification_method, "category": ac.category},
        )
        crit_nodes[ac.id] = acn
        if ac.requirement_id and ac.requirement_id in req_nodes_by_id:
            _upsert_edge(db, edge_cache, project_id, acn, req_nodes_by_id[ac.requirement_id], "VERIFIED_BY", weight=1.2, provenance="doneproof")

    evidences = db.query(DeliveryEvidence).filter(DeliveryEvidence.project_id == project_id).all()
    ev_nodes: dict[str, GraphNode] = {}
    for dev in evidences:
        evk = f"delivery_evidence:{dev.id}"
        active_keys.add(evk)
        evn = _upsert_node(
            db, node_cache, project_id, evk, "delivery_evidence", f"Evidence ({dev.evidence_type}): {dev.title}",
            summary=(dev.content_text or dev.source_url or "")[:300], status=dev.processing_status,
            entity_ref_type="delivery_evidence", entity_ref_id=dev.id, verification_state="verified",
            metadata={"content_hash": dev.content_hash[:16], "source_url": dev.source_url, "filename": dev.filename},
        )
        ev_nodes[dev.id] = evn
        for rid in (dev.linked_requirement_ids_json or []):
            if rid in req_nodes_by_id:
                _upsert_edge(db, edge_cache, project_id, req_nodes_by_id[rid], evn, "VERIFIED_BY", weight=1.2, provenance="doneproof")

    verif_results = db.query(VerificationResult).filter(VerificationResult.project_id == project_id).all()
    for vr in verif_results:
        vrk = f"verif:{vr.id}"
        active_keys.add(vrk)
        vrn = _upsert_node(
            db, node_cache, project_id, vrk, "verification_result", f"Verification [{vr.status.upper()}]",
            summary=vr.observed_result or vr.explanation, status=vr.status,
            entity_ref_type="verification_result", entity_ref_id=vr.id,
            verification_state="verified" if vr.status == "verified" else "proposed",
            metadata={"verification_method": vr.verification_method, "nli_label": vr.nli_label},
        )
        if vr.criterion_id in crit_nodes:
            _upsert_edge(db, edge_cache, project_id, crit_nodes[vr.criterion_id], vrn, "VERIFIED_BY", weight=1.25, provenance="doneproof")
        if vr.requirement_id and vr.requirement_id in req_nodes_by_id:
            _upsert_edge(db, edge_cache, project_id, req_nodes_by_id[vr.requirement_id], vrn, "VERIFIED_BY", weight=1.25, provenance="doneproof")
        for eid in (vr.supporting_evidence_ids_json or []):
            if eid in ev_nodes:
                _upsert_edge(db, edge_cache, project_id, vrn, ev_nodes[eid], "SUPPORTED_BY", weight=1.2, provenance="doneproof")

    # Prune stale deleted entities while keeping historical graph tidy
    for k, node in list(node_cache.items()):
        if k not in active_keys:
            db.delete(node)

    db.commit()
    final_nodes = db.query(GraphNode).filter(GraphNode.project_id == project_id).count()
    final_edges = db.query(GraphEdge).filter(GraphEdge.project_id == project_id).count()
    return {"nodes_count": final_nodes, "edges_count": final_edges}


# ---------------------------------------------------------------------------
# Cross-Document Conflict Intelligence (Semantic + Neural NLI + Numeric Diff)
# ---------------------------------------------------------------------------
_MONEY_RE = re.compile(r"(?:\$|USD\s*|INR\s*|EUR\s*|GBP\s*|₹)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_QTY_RE = re.compile(r"\b(\d+)\s+(pages?|videos?|screens?|revisions?|rounds?|weeks?|days?|months?|variants?|deliverables?|posts?|reels?)\b", re.IGNORECASE)
_NEG_RE = re.compile(r"\b(?:no|not|never|without|exclude|excluded|excluding|don't|do not|omit|skip|remove|drop)\b", re.IGNORECASE)


def _extract_sentences(text: str) -> list[str]:
    raw = re.split(r"(?<=[.!?\n])\s+", (text or "").strip())
    return [s.strip() for s in raw if len(s.strip()) >= 12][:40]


def detect_cross_document_conflicts(
    db: Session,
    project_id: str,
    new_source: SourceDocument,
) -> list[CrossDocumentConflict]:
    """Compare a newly uploaded shared SourceDocument against existing project requirements using
    384d semantic retrieval + Neural NLI + deterministic numeric/negation checks.
    Never silently overwrites existing confirmed/approved requirements, and NEVER generates
    shared cross-document conflicts from private freelancer_only notes!
    """
    if (new_source.visibility or "shared") != "shared":
        return []
    reqs = db.query(Requirement).filter(Requirement.project_id == project_id).all()
    if not reqs or not (new_source.content_text or "").strip():
        return []

    clauses = _extract_sentences(new_source.content_text)
    if not clauses:
        return []

    # Pre-embed clauses & requirements for fast semantic matching
    req_texts = [f"{r.title}. {r.description}. " + " ".join(e.source_quote for e in r.evidences[:2]) for r in reqs]
    try:
        all_vecs = embedding_engine.embed_batch(clauses + req_texts)
        clause_vecs = all_vecs[: len(clauses)]
        req_vecs = all_vecs[len(clauses) :]
    except Exception:
        clause_vecs = [[] for _ in clauses]
        req_vecs = [[] for _ in reqs]

    existing_pairs = {
        (c.original_requirement_id, c.new_source_id, c.conflict_type)
        for c in db.query(CrossDocumentConflict).filter(CrossDocumentConflict.project_id == project_id).all()
    }
    created: list[CrossDocumentConflict] = []

    for r_idx, req in enumerate(reqs):
        orig_quote = req.evidences[0].source_quote if req.evidences else req.description
        orig_source_id = req.evidences[0].source_id if req.evidences else None
        if orig_source_id == new_source.id:
            continue
        orig_text_full = f"{req.title}. {orig_quote}"
        orig_money = [float(m.replace(",", "")) for m in _MONEY_RE.findall(orig_text_full)]
        orig_qty = {unit.lower().rstrip("s"): int(num) for num, unit in _QTY_RE.findall(orig_text_full)}
        orig_is_exclusion = req.requirement_type == "negative_constraint" or bool(_NEG_RE.search(orig_quote))
        orig_toks = _tokens(orig_text_full)

        # Find top semantically/lexically related clauses in the new document
        scored_clauses: list[tuple[float, int, str]] = []
        for c_idx, clause in enumerate(clauses):
            sim = cosine_sim(req_vecs[r_idx], clause_vecs[c_idx]) if (req_vecs[r_idx] and clause_vecs[c_idx]) else 0.0
            lex = len(orig_toks & _tokens(clause)) / max(1, min(len(orig_toks), len(_tokens(clause))))
            comb = max(sim, lex * 0.85)
            if comb >= 0.36:
                scored_clauses.append((comb, c_idx, clause))
        scored_clauses.sort(key=lambda x: x[0], reverse=True)

        for comb_score, _c_idx, clause in scored_clauses[:2]:
            new_money = [float(m.replace(",", "")) for m in _MONEY_RE.findall(clause)]
            new_qty = {unit.lower().rstrip("s"): int(num) for num, unit in _QTY_RE.findall(clause)}
            new_is_neg = bool(_NEG_RE.search(clause))

            nli_res = nli_engine.predict(orig_quote, clause)
            nli_label = str(nli_res.label) if nli_res else "neutral"
            nli_conf = float(nli_res.confidence) if nli_res else 0.0

            conflict_type: Optional[str] = None
            severity = "medium"
            explanation = ""

            # 1. Budget change
            if orig_money and new_money and abs(orig_money[0] - new_money[0]) > 0.01:
                conflict_type = "budget_change"
                severity = "high"
                explanation = (
                    f"Budget mismatch detected: existing requirement '{req.title}' references {orig_money[0]:g}, "
                    f"whereas new source {new_source.source_code} states {new_money[0]:g}."
                )
            # 2. Quantity or timeline numeric change
            elif orig_qty and new_qty:
                for unit, old_v in orig_qty.items():
                    if unit in new_qty and new_qty[unit] != old_v:
                        conflict_type = "deadline_change" if unit in {"day", "week", "month"} else "quantity_change"
                        severity = "high"
                        explanation = (
                            f"Numeric scope conflict on '{req.title}': original specifies {old_v} {unit}(s), "
                            f"while {new_source.source_code} specifies {new_qty[unit]} {unit}(s)."
                        )
                        break
            # 3. Conflicting exclusion (excluded originally vs requested now, or confirmed originally vs excluded now)
            if not conflict_type and (orig_is_exclusion != new_is_neg) and comb_score >= 0.42:
                conflict_type = "conflicting_exclusion"
                severity = "high"
                explanation = (
                    f"Exclusion contradiction on '{req.title}': original scope and {new_source.source_code} "
                    f"disagree on whether this capability is included or excluded."
                )
            # 4. Direct Neural NLI contradiction
            if not conflict_type and nli_label == "contradiction" and nli_conf >= 0.62 and comb_score >= 0.44:
                conflict_type = "direct_contradiction"
                severity = "high"
                explanation = (
                    f"Neural NLI ({nli_res.model_used if nli_res else 'nli'}, conf {nli_conf:.2f}) detected a direct contradiction "
                    f"between existing requirement '{req.req_code}: {req.title}' and new source {new_source.source_code}."
                )

            if conflict_type:
                dedup_key = (req.id, new_source.id, conflict_type)
                if dedup_key in existing_pairs:
                    continue
                existing_pairs.add(dedup_key)
                cf = CrossDocumentConflict(
                    project_id=project_id,
                    original_requirement_id=req.id,
                    original_source_id=orig_source_id,
                    new_source_id=new_source.id,
                    conflict_type=conflict_type,
                    severity=severity,
                    original_quote=orig_quote[:500],
                    new_quote=clause[:500],
                    explanation=explanation,
                    nli_label=nli_label,
                    nli_confidence=round(float(nli_conf), 4),
                    affected_deliverables_json=[f"{req.req_code}: {req.title}"],
                    resolution_options_json=[
                        {"action": "resolved_keep_original", "label": "Keep original approved requirement"},
                        {"action": "resolved_accept_new", "label": "Accept new source wording (requires brief revision)"},
                        {"action": "resolved_merged", "label": "Clarify with customer before changing scope"},
                    ],
                    status="open",
                )
                db.add(cf)
                created.append(cf)
                break  # at most 1 primary conflict per requirement per new source

    if created:
        db.commit()
        sync_project_graph(db, project_id)
    return created


# ---------------------------------------------------------------------------
# Genuine GraphRAG Retrieval (Entity Seed + Bounded Traversal + Trace)
# ---------------------------------------------------------------------------
def graph_rag_retrieve(
    db: Session,
    project_id: str,
    query: str,
    viewer_role: str = "freelancer",
    max_depth: int = 2,
    max_nodes: int = 16,
) -> dict[str, Any]:
    """Bounded GraphRAG retrieval over persisted BriefDNA nodes and typed edges."""
    allowed_vis = ["shared", "freelancer_only"] if viewer_role == "freelancer" else ["shared"]
    nodes = (
        db.query(GraphNode)
        .filter(GraphNode.project_id == project_id, GraphNode.visibility.in_(allowed_vis))
        .all()
    )
    if not nodes:
        sync_project_graph(db, project_id)
        nodes = (
            db.query(GraphNode)
            .filter(GraphNode.project_id == project_id, GraphNode.visibility.in_(allowed_vis))
            .all()
        )
    if not nodes:
        return {"seed_nodes": [], "traversed_nodes": [], "traversed_edges": [], "context_text": "", "trace": {"hops": 0, "seed_count": 0, "expanded_count": 0}}

    node_by_id = {n.id: n for n in nodes}
    edges = (
        db.query(GraphEdge)
        .filter(GraphEdge.project_id == project_id, GraphEdge.visibility.in_(allowed_vis))
        .all()
    )
    adj: dict[str, list[tuple[GraphEdge, str, str]]] = {n.id: [] for n in nodes}
    for e in edges:
        if e.source_node_id in node_by_id and e.target_node_id in node_by_id:
            adj[e.source_node_id].append((e, e.target_node_id, "out"))
            adj[e.target_node_id].append((e, e.source_node_id, "in"))

    # Step 1: V9 Precision Entity-Linked Seed Scoring (exact code + title phrase + lexical + 384d neural semantic)
    q_low = (query or "").lower()
    _stop = {
        "what", "which", "where", "when", "why", "how", "does", "did", "are", "was", "were", "the",
        "and", "for", "with", "from", "that", "this", "about", "into", "show", "list", "find",
        "check", "tell", "have", "has", "been", "being", "their", "they", "them", "our", "your",
    }
    q_toks = {t for t in _tokens(query) if t not in _stop} or _tokens(query)
    code_matches = set(re.findall(r"\b(?:req|src|q|ac|m)-?\d+\b", q_low))

    node_texts = [f"{n.node_type} {n.label} {n.summary}" for n in nodes]
    try:
        all_embs = embedding_engine.embed_batch([query] + node_texts)
        q_emb = all_embs[0]
        n_embs = all_embs[1:]
    except Exception:
        q_emb = []
        n_embs = [[] for _ in nodes]

    scored_seeds: list[tuple[float, GraphNode]] = []
    node_query_sim: dict[str, float] = {}
    for idx, n in enumerate(nodes):
        if n.node_type == "project":
            continue
        label_low = (n.label or "").lower()
        blob = f"{label_low} {(n.summary or '').lower()}"
        n_toks = {t for t in _tokens(blob) if t not in _stop}
        label_toks = {t for t in _tokens(label_low) if t not in _stop}
        lex = len(q_toks & n_toks) / max(1, len(q_toks)) if q_toks else 0.0
        label_lex = len(q_toks & label_toks) / max(1, len(q_toks)) if q_toks else 0.0
        sem = float(cosine_sim(q_emb, n_embs[idx])) if (q_emb and n_embs[idx]) else 0.0
        node_query_sim[n.id] = max(0.0, sem) * 0.55 + lex * 0.25 + label_lex * 0.20

        # Exact code or entity-label match boost (e.g. REQ-001, SRC-002, AC-001, M1)
        exact_boost = 0.85 if (code_matches and any(cm in label_low for cm in code_matches)) else (
            0.40 if (code_matches and any(cm in blob for cm in code_matches)) else 0.0
        )

        # Intent-specific node-type alignment (only when semantic/lexical signal exists, preventing false distractor seeds)
        has_content_signal = (lex >= 0.12) or (sem >= 0.35) or (exact_boost > 0)
        intent_boost = 0.0
        if has_content_signal:
            if any(w in q_low for w in ("conflict", "contradict", "mismatch", "disagree")) and n.node_type == "conflict":
                intent_boost = 0.36
            elif any(w in q_low for w in ("exclude", "exclusion", "out of scope", "prohibited", "forbidden")) and (
                n.node_type == "requirement" and (n.metadata_json or {}).get("requirement_type") == "negative_constraint"
            ):
                intent_boost = 0.38
            elif any(w in q_low for w in ("depend", "block", "impact", "task", "milestone")) and n.node_type in {"task", "milestone", "requirement"}:
                intent_boost = 0.22
            elif any(w in q_low for w in ("verify", "proof", "doneproof", "deliver", "evidence", "accept", "criterion")) and n.node_type in {"verification_result", "delivery_evidence", "acceptance_criterion"}:
                intent_boost = 0.30
            elif any(w in q_low for w in ("source", "quote", "origin", "document", "where", "why")) and n.node_type in {"source_document", "source_quote", "answer"}:
                intent_boost = 0.24
            elif any(w in q_low for w in ("brief", "version", "approved", "govern", "supersede")) and n.node_type in {"brief_version", "decision"}:
                intent_boost = 0.30
            elif any(w in q_low for w in ("question", "clarif", "answer", "unresolved", "open")) and n.node_type in {"question", "answer"}:
                intent_boost = 0.28

        score = (0.44 * max(0.0, sem)) + (0.28 * lex) + (0.22 * label_lex) + exact_boost + intent_boost
        score *= VERIFICATION_WEIGHTS.get(n.verification_state, 1.0)
        scored_seeds.append((round(float(score), 4), n))

    scored_seeds.sort(key=lambda pair: pair[0], reverse=True)
    # Keep tightly focused high-signal seeds; avoid flooding off-target seeds when primary lead is clear
    if code_matches and scored_seeds and scored_seeds[0][0] >= 0.85:
        seed_threshold = max(0.75, scored_seeds[0][0] * 0.68)
        filtered_seeds = [pair for pair in scored_seeds if pair[0] >= seed_threshold][:2]
    elif len(scored_seeds) >= 2 and scored_seeds[0][0] >= max(0.45, scored_seeds[1][0] * 1.28):
        filtered_seeds = [scored_seeds[0]]
    else:
        seed_threshold = max(0.28, (scored_seeds[0][0] * 0.58) if scored_seeds else 0.28)
        filtered_seeds = [pair for pair in scored_seeds if pair[0] >= seed_threshold][:2]
    top_seeds = filtered_seeds or scored_seeds[: min(2, len(scored_seeds))]

    # V9 FIX: Intent-aware preferred edge types using ACTUAL persisted edge relation names!
    preferred_edges: set[str] = {
        "SUPPORTED_BY", "EXTRACTED_FROM", "CONTRADICTS", "EXCLUDES", "VERIFIED_BY",
        "DEPENDS_ON", "IMPLEMENTED_BY", "APPROVED_IN", "CLARIFIES", "RESOLVES", "AFFECTS", "SUPERSEDES",
    }
    if any(w in q_low for w in ("conflict", "contradict", "mismatch", "disagree")):
        preferred_edges = {"CONTRADICTS", "EXCLUDES", "EXTRACTED_FROM", "SUPPORTED_BY", "RESOLVES"}
    elif any(w in q_low for w in ("verify", "proof", "doneproof", "criterion", "delivery", "evidence")):
        preferred_edges = {"VERIFIED_BY", "SUPPORTED_BY", "APPROVED_IN"}
    elif any(w in q_low for w in ("depend", "task", "milestone", "deliverable", "impact", "implement")):
        preferred_edges = {"DEPENDS_ON", "IMPLEMENTED_BY", "AFFECTS", "APPROVED_IN", "SUPPORTED_BY"}
    elif any(w in q_low for w in ("source", "quote", "origin", "document", "where", "why")):
        preferred_edges = {"SUPPORTED_BY", "EXTRACTED_FROM", "CLARIFIES", "RESOLVES", "CONTRADICTS"}
    elif any(w in q_low for w in ("brief", "version", "approved", "govern", "supersede")):
        preferred_edges = {"APPROVED_IN", "SUPERSEDES", "AFFECTS", "VERIFIED_BY"}
    elif any(w in q_low for w in ("question", "clarif", "answer")):
        preferred_edges = {"CLARIFIES", "RESOLVES", "DEPENDS_ON", "SUPPORTED_BY"}
    elif any(w in q_low for w in ("exclude", "exclusion", "out of scope")):
        preferred_edges = {"EXCLUDES", "SUPPORTED_BY", "EXTRACTED_FROM", "CONTRADICTS", "VERIFIED_BY"}

    # Step 2: Precision-gated bounded BFS traversal up to `max_depth`
    visited: dict[str, dict[str, Any]] = {}
    queue: deque[tuple[str, int, list[str]]] = deque()
    for sc, sn in top_seeds:
        visited[sn.id] = {
            "node": sn,
            "score": sc,
            "hop": 0,
            "path": [f"{sn.node_type}:{sn.label}"],
            "via_relations": [],
        }
        queue.append((sn.id, 0, []))

    traversed_edges_out: list[dict[str, Any]] = []
    seen_edge_ids: set[str] = set()
    effective_cap = min(max_nodes, 6)

    while queue and len(visited) < effective_cap:
        cur_id, depth, rel_chain = queue.popleft()
        if depth >= max_depth:
            continue
        cur_score = visited[cur_id]["score"]
        neighbors = sorted(
            adj.get(cur_id, []),
            key=lambda item: (
                (1.65 if item[0].relation_type in preferred_edges else 0.40)
                * RELATION_WEIGHTS.get(item[0].relation_type, 1.0)
                * (0.45 + node_query_sim.get(item[1], 0.0))
            ),
            reverse=True,
        )
        for edge, nbr_id, direction in neighbors:
            nbr = node_by_id.get(nbr_id)
            if not nbr or nbr.node_type == "project":
                continue
            is_preferred_edge = edge.relation_type in preferred_edges
            direct_sim = node_query_sim.get(nbr_id, 0.0)
            # Always suppress generic RELATES_TO fan-out & off-intent edges; keep direct 1-hop preferred evidence!
            if edge.relation_type == "RELATES_TO" and direct_sim < 0.35:
                continue
            if depth >= 1 and not is_preferred_edge:
                continue
            if not is_preferred_edge and direct_sim < 0.28:
                continue

            if edge.id not in seen_edge_ids:
                seen_edge_ids.add(edge.id)
                traversed_edges_out.append({
                    "id": edge.id,
                    "source_node_id": edge.source_node_id,
                    "target_node_id": edge.target_node_id,
                    "relation_type": edge.relation_type,
                    "verification_state": edge.verification_state,
                    "evidence_quote": edge.evidence_quote,
                })
            if nbr_id not in visited and len(visited) < effective_cap:
                hop_decay = 0.82 if depth == 0 else 0.54
                rel_w = RELATION_WEIGHTS.get(edge.relation_type, 1.0) * (1.30 if is_preferred_edge else 0.65)
                ver_w = VERIFICATION_WEIGHTS.get(nbr.verification_state, 1.0)
                nbr_score = round(float((cur_score * hop_decay * rel_w + direct_sim * 0.42) * ver_w), 4)
                if nbr_score < 0.25 and depth >= 1:
                    continue
                new_chain = rel_chain + [f"{edge.relation_type}({direction})"]
                visited[nbr_id] = {
                    "node": nbr,
                    "score": nbr_score,
                    "hop": depth + 1,
                    "path": visited[cur_id]["path"] + [f"--[{edge.relation_type}]--> {nbr.node_type}:{nbr.label}"],
                    "via_relations": new_chain,
                }
                queue.append((nbr_id, depth + 1, new_chain))

    ranked_items = sorted(visited.values(), key=lambda x: (x["score"], -x["hop"]), reverse=True)
    # V9 Precision Tail Pruning: preserve top seed + direct 1-hop preferred-relation evidence (capped floor prevents exact-seed starvation!)
    if ranked_items:
        top_sc = ranked_items[0]["score"]
        score_floor = max(0.28, min(0.55, top_sc * 0.36))
        pruned = [
            it for idx, it in enumerate(ranked_items)
            if idx < 3 or it["hop"] <= 1 or it["score"] >= score_floor
        ]
        ranked_items = pruned[:5]
    kept_ids = {item["node"].id for item in ranked_items}
    traversed_edges_out = [
        e for e in traversed_edges_out
        if e["source_node_id"] in kept_ids and e["target_node_id"] in kept_ids
    ]
    serialized_nodes = [
        {
            "id": item["node"].id,
            "canonical_key": item["node"].canonical_key,
            "node_type": item["node"].node_type,
            "label": item["node"].label,
            "summary": item["node"].summary[:280],
            "status": item["node"].status,
            "verification_state": item["node"].verification_state,
            "score": item["score"],
            "hop": item["hop"],
            "via_relations": item["via_relations"],
            "path": item["path"],
            "entity_ref_id": item["node"].entity_ref_id,
        }
        for item in ranked_items
    ]
    context_lines = [
        f"- [hop={item['hop']} | {item['node'].node_type} | {item['node'].verification_state}"
        + (f" | via={' -> '.join(item['via_relations'])}" if item["via_relations"] else "")
        + f"] {item['node'].label}: {item['node'].summary[:220]}"
        for item in ranked_items[:12]
    ]
    graph_trace_steps = [
        {
            "from_node_id": e["source_node_id"],
            "from_label": node_by_id[e["source_node_id"]].label if e["source_node_id"] in node_by_id else e["source_node_id"],
            "relation": e["relation_type"],
            "edge_type": e["relation_type"],
            "to_node_id": e["target_node_id"],
            "to_label": node_by_id[e["target_node_id"]].label if e["target_node_id"] in node_by_id else e["target_node_id"],
        }
        for e in traversed_edges_out[:24]
    ]
    ctx_text = "\n".join(context_lines)
    return {
        "seed_nodes": [n for n in serialized_nodes if n["hop"] == 0],
        "traversed_nodes": serialized_nodes,
        "traversed_edges": traversed_edges_out[:24],
        "graph_trace": graph_trace_steps,
        "context_text": ctx_text,
        "graph_context_text": ctx_text,
        "trace": {
            "max_depth": max_depth,
            "seed_count": sum(1 for n in serialized_nodes if n["hop"] == 0),
            "expanded_count": sum(1 for n in serialized_nodes if n["hop"] > 0),
            "total_edges_traversed": len(traversed_edges_out),
            "embedding_model": embedding_engine.model_name,
            "embedding_is_neural": embedding_engine.is_neural,
        },
    }


async def query_briefdna_with_graphrag(
    db: Session,
    project: Project,
    query: str,
    viewer_role: str = "freelancer",
    max_depth: int = 2,
) -> dict[str, Any]:
    """Answer a relationship-dependent project question using genuine GraphRAG traversal + grounded LLM."""
    retrieval = graph_rag_retrieve(db, project.id, query, viewer_role=viewer_role, max_depth=max_depth)
    if not retrieval["traversed_nodes"]:
        return {
            "answer": "No connected BriefDNA graph records exist for this project yet. Run analysis or upload supporting sources first.",
            "provider_used": "graphrag_empty",
            "model_used": "briefdna-graphrag-v7",
            "used_fallback": False,
            "retrieval": retrieval,
        }

    sys_prompt = (
        "You are BriefDNA GraphRAG, an evidence-grounded project knowledge-graph assistant. "
        "Answer the user's question strictly using the connected graph nodes, relationship paths, and source quotes below. "
        "Cite node labels/codes and explain the relationship chain (e.g., which source supports a requirement, which task implements it, "
        "or which document contradicts it). Never invent unrecorded facts."
    )
    user_prompt = (
        f"Project: {project.title} (Role: {viewer_role})\n"
        f"GraphRAG Connected Evidence (Seed + Hop Traversal):\n{retrieval['context_text']}\n\n"
        f"Question: {query}"
    )
    llm_res = await llm_provider.generate_text(sys_prompt, user_prompt, temperature=0.1)
    if llm_res.ok and llm_res.content.strip():
        return {
            "answer": llm_res.content.strip(),
            "provider_used": llm_res.provider,
            "model_used": llm_res.model,
            "processing_mode": f"live_{llm_res.provider}_graphrag",
            "used_fallback": False,
            "retrieval": retrieval,
        }

    # Grounded deterministic graph-path synthesis fallback
    lines = [f"BriefDNA GraphRAG connected findings for '{query}':"]
    for n in retrieval["traversed_nodes"][:8]:
        via = f" (via {' -> '.join(n['via_relations'])})" if n["via_relations"] else " (direct match)"
        lines.append(f"- [{n['node_type']}] {n['label']}{via}: {n['summary'][:160]}")
    return {
        "answer": "\n".join(lines),
        "provider_used": "deterministic_graphrag",
        "model_used": "briefdna-graphrag-v7",
        "processing_mode": "deterministic_fallback",
        "used_fallback": True,
        "retrieval": retrieval,
    }


def get_requirement_evolution(db: Session, project_id: str, requirement_id: str, viewer_role: str = "freelancer") -> dict[str, Any]:
    """Return full chronological lineage & connected graph neighborhood for one requirement."""
    req = db.query(Requirement).filter(Requirement.id == requirement_id, Requirement.project_id == project_id).first()
    if not req:
        return {}

    allowed_vis = ["shared", "freelancer_only"] if viewer_role == "freelancer" else ["shared"]
    req_node = (
        db.query(GraphNode)
        .filter(GraphNode.project_id == project_id, GraphNode.canonical_key == f"req:{req.id}")
        .first()
    )
    if not req_node:
        sync_project_graph(db, project_id)
        req_node = (
            db.query(GraphNode)
            .filter(GraphNode.project_id == project_id, GraphNode.canonical_key == f"req:{req.id}")
            .first()
        )

    timeline: list[dict[str, Any]] = []
    for ev in req.evidences:
        timeline.append({
            "stage": "origin_evidence",
            "timestamp": ev.created_at.isoformat() if ev.created_at else None,
            "label": f"Extracted from {ev.source_code} (p.{ev.page_number})",
            "detail": ev.source_quote,
            "verified": ev.exact_match_verified,
            "nli_label": ev.nli_label,
        })

    qs = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project_id).all()
    for q in qs:
        if q.requirement_id == req.id or req.id in (q.related_requirement_ids or []) or req.req_code in (q.related_requirement_ids or []):
            timeline.append({
                "stage": "clarification_question",
                "timestamp": q.created_at.isoformat() if q.created_at else None,
                "label": f"{q.question_code} [{q.status}]",
                "detail": q.question_text,
            })
            for a in q.answers:
                timeline.append({
                    "stage": "clarification_answer",
                    "timestamp": a.created_at.isoformat() if a.created_at else None,
                    "label": f"Answered by {a.answered_by_role} ({a.answer_type})",
                    "detail": a.answer_text,
                })

    conflicts = db.query(CrossDocumentConflict).filter(
        CrossDocumentConflict.project_id == project_id,
        CrossDocumentConflict.original_requirement_id == req.id,
    ).all()
    for cf in conflicts:
        timeline.append({
            "stage": "cross_document_conflict",
            "timestamp": cf.created_at.isoformat() if cf.created_at else None,
            "label": f"Conflict ({cf.conflict_type}) · {cf.status}",
            "detail": cf.explanation,
            "new_quote": cf.new_quote,
        })

    tasks = db.query(Task).filter(Task.project_id == project_id, Task.requirement_id == req.id).all()
    for t in tasks:
        if viewer_role != "freelancer" and not t.customer_visible:
            continue
        timeline.append({
            "stage": "execution_task",
            "timestamp": t.created_at.isoformat() if t.created_at else None,
            "label": f"Task [{t.status}]: {t.title}",
            "detail": t.description,
        })

    verifs = db.query(VerificationResult).filter(
        VerificationResult.project_id == project_id,
        VerificationResult.requirement_id == req.id,
    ).all()
    for vr in verifs:
        timeline.append({
            "stage": "delivery_verification",
            "timestamp": vr.created_at.isoformat() if vr.created_at else None,
            "label": f"DoneProof [{vr.status}] ({vr.verification_method})",
            "detail": vr.observed_result or vr.explanation,
        })

    connected_edges: list[dict[str, Any]] = []
    if req_node:
        edges = (
            db.query(GraphEdge)
            .filter(
                GraphEdge.project_id == project_id,
                GraphEdge.visibility.in_(allowed_vis),
                (GraphEdge.source_node_id == req_node.id) | (GraphEdge.target_node_id == req_node.id),
            )
            .all()
        )
        all_nodes = {n.id: n for n in db.query(GraphNode).filter(GraphNode.project_id == project_id, GraphNode.visibility.in_(allowed_vis)).all()}
        for e in edges:
            other_id = e.target_node_id if e.source_node_id == req_node.id else e.source_node_id
            other = all_nodes.get(other_id)
            if other:
                connected_edges.append({
                    "relation_type": e.relation_type,
                    "direction": "outgoing" if e.source_node_id == req_node.id else "incoming",
                    "node_id": other.id,
                    "node_type": other.node_type,
                    "node_label": other.label,
                    "node_status": other.status,
                    "verification_state": e.verification_state,
                    "evidence_quote": e.evidence_quote,
                })

    timeline.sort(key=lambda item: item.get("timestamp") or "")
    return {
        "requirement": {
            "id": req.id,
            "req_code": req.req_code,
            "title": req.title,
            "description": req.description,
            "status": req.status,
            "requirement_type": req.requirement_type,
            "semantic_support": req.semantic_support,
            "human_corrected": req.human_corrected,
        },
        "timeline": timeline,
        "connected_edges": connected_edges,
    }
