"""BriefDNA: Living Project Knowledge Graph, Cross-Document NLI Conflict Detector & Entity-Linked GraphRAG."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.retrieval.rag_engine import cosine_sim
from app.models.entities import (
    AlignmentFinding,
    BriefVersion,
    ClarificationQuestion,
    CrossDocumentConflict,
    GraphEdge,
    GraphNode,
    Milestone,
    Project,
    Requirement,
    RequirementEvidence,
    SourceDocument,
    Task,
    TaskDependency,
    User,
)
from app.security.auth import log_audit
from app.services.project_service import notify_project_members

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "will", "must",
    "should", "could", "would", "have", "need", "want", "make", "using", "based",
    "system", "platform", "project", "feature", "page", "pages", "support",
}

NEG_CUES = re.compile(r"\b(?:no|not|without|never|exclude|excluding|skip|out of scope|disabled)\b", re.I)
MONEY_RE = re.compile(r"(?:\$|USD\s*|INR\s*|Rs\.?\s*|EUR\s*)\s*\d[\d,]*(?:\.\d+)?", re.I)
DATE_TOKEN_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}|\d+\s+(?:days?|weeks?|months?))\b",
    re.I,
)


def _content_tokens(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(t) >= 3 and t not in STOPWORDS
    }


def canonicalize_entity_key(label: str) -> str:
    toks = sorted(_content_tokens(label))
    if not toks:
        return re.sub(r"[^a-z0-9]+", "_", (label or "entity").lower()).strip("_")[:60] or "entity"
    return "_".join(toks[:5])[:80]


def _allowed_visibilities(viewer_role: str) -> set[str]:
    if viewer_role == "freelancer":
        return {"shared", "freelancer_private"}
    if viewer_role == "customer":
        return {"shared", "customer_private"}
    return {"shared"}


def _split_source_claims(content_text: str) -> list[str]:
    claims: list[str] = []
    for seg in re.split(r"(?<=[.!?])\s+|\n+", content_text or ""):
        cleaned = seg.strip()
        if len(cleaned) >= 12 and not cleaned.lower().startswith("[extracted"):
            claims.append(cleaned[:280])
    return claims[:18]


def _pair_is_numeric_or_negation_conflict(a: str, b: str) -> tuple[bool, float, str]:
    toks_a = _content_tokens(a)
    toks_b = _content_tokens(b)
    overlap = toks_a & toks_b
    if len(overlap) < 1:
        return False, 0.0, ""

    neg_a = bool(NEG_CUES.search(a))
    neg_b = bool(NEG_CUES.search(b))
    if neg_a != neg_b and len(overlap) >= 2:
        return True, 0.86, "Opposite polarity (included vs explicitly excluded) on shared topic"

    m_a = MONEY_RE.findall(a)
    m_b = MONEY_RE.findall(b)
    if m_a and m_b and m_a[0].lower().replace(",", "") != m_b[0].lower().replace(",", "") and (
        "budget" in (toks_a | toks_b) or "cost" in (toks_a | toks_b) or "price" in (toks_a | toks_b)
    ):
        return True, 0.84, "Conflicting budget or pricing figures across sources"

    d_a = DATE_TOKEN_RE.findall(a)
    d_b = DATE_TOKEN_RE.findall(b)
    if d_a and d_b and d_a[0].lower() != d_b[0].lower() and (
        {"deadline", "launch", "delivery", "date", "deliver", "timeline", "by"} & (set(a.lower().split()) | set(b.lower().split()))
    ):
        return True, 0.83, "Conflicting deadline or delivery dates across sources"

    if nli_engine.is_neural:
        res_ab = nli_engine.predict(a, b)
        res_ba = nli_engine.predict(b, a)
        best_contra = max(
            res_ab.scores.get("contradiction", 0.0) if res_ab else 0.0,
            res_ba.scores.get("contradiction", 0.0) if res_ba else 0.0,
        )
        if best_contra >= 0.58:
            return True, round(best_contra, 3), f"Neural NLI contradiction score {best_contra:.2f}"

    return False, 0.0, ""


def _detect_cross_source_conflicts(db: Session, project: Project, sources: list[SourceDocument]) -> list[CrossDocumentConflict]:
    existing = db.query(CrossDocumentConflict).filter(CrossDocumentConflict.project_id == project.id).all()
    existing_by_pair: dict[tuple[str, str], CrossDocumentConflict] = {
        (c.statement_a.strip()[:200], c.statement_b.strip()[:200]): c for c in existing
    }
    created_or_kept: list[CrossDocumentConflict] = []
    seen_keys: set[tuple[str, str]] = set()

    if len(sources) >= 2:
        claim_pairs: list[tuple[SourceDocument, str]] = []
        for src in sources:
            if src.visibility != "shared":
                continue
            for cl in _split_source_claims(src.content_text):
                claim_pairs.append((src, cl))

        for i in range(len(claim_pairs)):
            src_a, st_a = claim_pairs[i]
            for j in range(i + 1, len(claim_pairs)):
                src_b, st_b = claim_pairs[j]
                if src_a.id == src_b.id:
                    continue
                is_conf, score, c_reason = _pair_is_numeric_or_negation_conflict(st_a, st_b)
                if not is_conf:
                    continue
                pair_key = (st_a.strip()[:200], st_b.strip()[:200])
                rev_key = (pair_key[1], pair_key[0])
                if pair_key in seen_keys or rev_key in seen_keys:
                    continue
                seen_keys.add(pair_key)
                if pair_key in existing_by_pair:
                    created_or_kept.append(existing_by_pair[pair_key])
                    continue
                conflict = CrossDocumentConflict(
                    project_id=project.id,
                    title=f"{src_a.source_code} vs {src_b.source_code}: {c_reason[:120]}",
                    conflict_type="cross_source_contradiction",
                    severity="high" if score >= 0.80 else "medium",
                    statement_a=st_a,
                    source_a_ref=src_a.source_code,
                    statement_b=st_b,
                    source_b_ref=src_b.source_code,
                    nli_contradiction_score=round(score, 3),
                    status="open",
                )
                db.add(conflict)
                created_or_kept.append(conflict)
                if len(created_or_kept) >= 12:
                    break
            if len(created_or_kept) >= 12:
                break

    # Always keep previously resolved/dismissed conflicts for historical auditability
    kept_ids = {c.id for c in created_or_kept if c.id}
    for old in existing:
        if old.status != "open" and old.id not in kept_ids:
            created_or_kept.append(old)
    db.flush()
    return created_or_kept


def build_or_refresh_briefdna(db: Session, project: Project) -> dict[str, Any]:
    """Build or refresh a project's living Knowledge Graph (BriefDNA) from verified persisted records."""
    db.query(GraphEdge).filter(GraphEdge.project_id == project.id).delete(synchronize_session=False)
    db.query(GraphNode).filter(GraphNode.project_id == project.id).delete(synchronize_session=False)
    db.flush()

    sources = db.query(SourceDocument).filter(SourceDocument.project_id == project.id).order_by(SourceDocument.source_code.asc()).all()
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).order_by(Requirement.req_code.asc()).all()
    evidences = (
        db.query(RequirementEvidence)
        .join(Requirement, RequirementEvidence.requirement_id == Requirement.id)
        .filter(Requirement.project_id == project.id)
        .all()
    )
    questions = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    briefs = db.query(BriefVersion).filter(BriefVersion.project_id == project.id).order_by(BriefVersion.version_number.desc()).all()
    tasks = db.query(Task).filter(Task.project_id == project.id).all()
    deps = (
        db.query(TaskDependency)
        .join(Task, TaskDependency.task_id == Task.id)
        .filter(Task.project_id == project.id)
        .all()
    )
    milestones = db.query(Milestone).filter(Milestone.project_id == project.id).all()
    findings = db.query(AlignmentFinding).filter(AlignmentFinding.project_id == project.id).all()

    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    key_to_node: dict[str, GraphNode] = {}
    canon_to_node: dict[str, GraphNode] = {}

    def add_node(
        node_key: str,
        node_type: str,
        label: str,
        *,
        status: str = "active",
        visibility: str = "shared",
        source_ref: Optional[str] = None,
        source_quote: Optional[str] = None,
        confidence: float = 1.0,
        metadata: Optional[dict[str, Any]] = None,
    ) -> GraphNode:
        if node_key in key_to_node:
            return key_to_node[node_key]
        canon = canonicalize_entity_key(label)
        node = GraphNode(
            project_id=project.id,
            node_key=node_key[:120],
            node_type=node_type[:40],
            label=label[:300],
            canonical_key=canon,
            status=status[:40],
            visibility=visibility,
            source_ref=source_ref[:120] if source_ref else None,
            source_quote=source_quote,
            confidence=confidence,
            metadata_json=metadata or {},
        )
        db.add(node)
        db.flush()
        nodes.append(node)
        key_to_node[node_key] = node
        canon_to_node.setdefault(canon, node)
        return node

    def add_edge(
        from_node: GraphNode,
        to_node: GraphNode,
        relation_type: str,
        *,
        weight: float = 1.0,
        evidence_quote: Optional[str] = None,
        visibility: Optional[str] = None,
        metadata: Optional[dict[str, Any]] = None,
    ) -> GraphEdge:
        vis = visibility or (
            "freelancer_private"
            if ("freelancer_private" in {from_node.visibility, to_node.visibility})
            else "shared"
        )
        edge = GraphEdge(
            project_id=project.id,
            from_node_id=from_node.id,
            to_node_id=to_node.id,
            relation_type=relation_type[:48],
            weight=weight,
            evidence_quote=evidence_quote,
            visibility=vis,
            metadata_json=metadata or {},
        )
        db.add(edge)
        edges.append(edge)
        return edge

    # 1. Source document nodes
    src_id_to_node: dict[str, GraphNode] = {}
    for src in sources:
        s_node = add_node(
            f"src:{src.id}",
            "source_doc",
            f"{src.source_code}: {src.title}",
            status=src.extraction_status,
            visibility=src.visibility or "shared",
            source_ref=src.source_code,
            source_quote=(src.content_text or "")[:180],
            metadata={"source_type": src.source_type, "filename": src.filename},
        )
        src_id_to_node[src.id] = s_node

    # 2. Requirement / constraint / exclusion / timeline / budget / responsibility nodes
    ev_by_req: dict[str, list[RequirementEvidence]] = {}
    for ev in evidences:
        ev_by_req.setdefault(ev.requirement_id, []).append(ev)

    req_id_to_node: dict[str, GraphNode] = {}
    excl_nodes: list[GraphNode] = []
    for req in reqs:
        ntype = "exclusion" if req.requirement_type == "negative_constraint" else (
            req.category if req.category in {"timeline", "budget"} else (
                "responsibility" if req.requirement_type == "responsibility" else "requirement"
            )
        )
        req_evs = ev_by_req.get(req.id, [])
        primary_ev = req_evs[0] if req_evs else None
        r_node = add_node(
            f"req:{req.id}",
            ntype,
            f"{req.req_code}: {req.title}",
            status=req.status,
            visibility="shared",
            source_ref=primary_ev.source_code if primary_ev else None,
            source_quote=primary_ev.source_quote if primary_ev else None,
            confidence=primary_ev.nli_confidence if primary_ev else 0.75,
            metadata={
                "req_code": req.req_code,
                "category": req.category,
                "requirement_type": req.requirement_type,
                "priority": req.priority,
                "semantic_support": req.semantic_support,
            },
        )
        req_id_to_node[req.id] = r_node
        if ntype == "exclusion":
            excl_nodes.append(r_node)
        for ev in req_evs:
            s_node = src_id_to_node.get(ev.source_id)
            if s_node:
                add_edge(r_node, s_node, "evidenced_by", weight=ev.nli_confidence or 0.9, evidence_quote=ev.source_quote)

    # 3. Clarification Decision nodes
    for q in questions:
        latest_ans_type = q.answers[-1].answer_type if q.answers else None
        q_node = add_node(
            f"decision:{q.id}",
            "decision",
            f"{q.question_code}: {q.question_text[:180]}",
            status=q.status,
            visibility="shared",
            metadata={"dimension": q.dimension, "priority": q.priority, "answer_type": latest_ans_type},
        )
        for req_id in q.related_requirement_ids or []:
            r_node = req_id_to_node.get(req_id)
            if r_node:
                add_edge(q_node, r_node, "clarifies")

    # 4. Brief versions
    latest_brief = briefs[0] if briefs else None
    if latest_brief:
        b_node = add_node(
            f"brief:{latest_brief.id}",
            "brief_version",
            f"{latest_brief.label} ({latest_brief.status})",
            status=latest_brief.status,
            visibility="shared",
            metadata={"version_number": latest_brief.version_number, "content_hash": latest_brief.content_hash},
        )
        for r_node in req_id_to_node.values():
            if r_node.status in {"confirmed", "unclear"}:
                add_edge(b_node, r_node, "includes_requirement" if r_node.status == "confirmed" else "flags_unclear")

    # 5. Milestones & Tasks
    ms_id_to_node: dict[str, GraphNode] = {}
    for ms in milestones:
        m_node = add_node(
            f"ms:{ms.id}",
            "milestone",
            f"Milestone {ms.sequence_order}: {ms.title}",
            status=ms.status,
            visibility="shared",
            metadata={"target_date": ms.target_date},
        )
        ms_id_to_node[ms.id] = m_node

    task_id_to_node: dict[str, GraphNode] = {}
    for t in tasks:
        t_vis = "shared" if t.customer_visible else "freelancer_private"
        t_node = add_node(
            f"task:{t.id}",
            "task",
            t.title,
            status=t.status,
            visibility=t_vis,
            metadata={"priority": t.priority, "estimated_effort": t.estimated_effort},
        )
        task_id_to_node[t.id] = t_node
        if t.milestone_id and t.milestone_id in ms_id_to_node:
            add_edge(t_node, ms_id_to_node[t.milestone_id], "belongs_to_milestone", visibility=t_vis)
        if t.requirement_id and t.requirement_id in req_id_to_node:
            add_edge(t_node, req_id_to_node[t.requirement_id], "derives_from", visibility=t_vis)

    for dep in deps:
        tn = task_id_to_node.get(dep.task_id)
        dn = task_id_to_node.get(dep.depends_on_task_id)
        if tn and dn:
            add_edge(tn, dn, "depends_on")

    # 6. Cross-document contradictions & Alignment conflicts
    cross_conflicts = _detect_cross_source_conflicts(db, project, sources)
    for cf in cross_conflicts:
        c_node = add_node(
            f"conflict:{cf.id}",
            "conflict",
            cf.title,
            status=cf.status,
            visibility="shared",
            source_ref=f"{cf.source_a_ref} <-> {cf.source_b_ref}",
            source_quote=f"{cf.statement_a} || {cf.statement_b}",
            confidence=cf.nli_contradiction_score,
            metadata={"severity": cf.severity, "type": cf.conflict_type},
        )
        for src in sources:
            if src.source_code in {cf.source_a_ref, cf.source_b_ref} and src.id in src_id_to_node:
                add_edge(c_node, src_id_to_node[src.id], "conflicts_with")

    for af in findings:
        if af.alignment_status in {"contradiction", "missing_expectation", "scope_risk"}:
            add_node(
                f"align:{af.id}",
                "alignment_gap",
                f"[{af.alignment_status}] {af.topic}",
                status=af.alignment_status,
                visibility="shared",
                source_quote=af.difference_explanation,
            )

    db.flush()
    return {
        "nodes_count": len(nodes),
        "edges_count": len(edges),
        "cross_conflicts_count": len([c for c in cross_conflicts if c.status == "open"]),
    }


def serialize_briefdna_for_viewer(db: Session, project: Project, viewer_role: str) -> dict[str, Any]:
    allowed_vis = _allowed_visibilities(viewer_role)
    nodes = (
        db.query(GraphNode)
        .filter(GraphNode.project_id == project.id, GraphNode.visibility.in_(allowed_vis))
        .order_by(GraphNode.node_type.asc(), GraphNode.label.asc())
        .all()
    )
    visible_node_ids = {n.id for n in nodes}
    edges = (
        db.query(GraphEdge)
        .filter(GraphEdge.project_id == project.id, GraphEdge.visibility.in_(allowed_vis))
        .all()
    )
    filtered_edges = [e for e in edges if e.from_node_id in visible_node_ids and e.to_node_id in visible_node_ids]
    conflicts = (
        db.query(CrossDocumentConflict)
        .filter(CrossDocumentConflict.project_id == project.id)
        .order_by(CrossDocumentConflict.created_at.desc())
        .all()
    )

    by_type: dict[str, int] = {}
    for n in nodes:
        by_type[n.node_type] = by_type.get(n.node_type, 0) + 1

    return {
        "project_id": project.id,
        "viewer_role": viewer_role,
        "stats": {
            "total_nodes": len(nodes),
            "total_edges": len(filtered_edges),
            "open_cross_conflicts": sum(1 for c in conflicts if c.status == "open"),
            "nodes_by_type": by_type,
        },
        "nodes": [
            {
                "id": n.id,
                "node_key": n.node_key,
                "node_type": n.node_type,
                "label": n.label,
                "canonical_key": n.canonical_key,
                "status": n.status,
                "visibility": n.visibility,
                "source_ref": n.source_ref,
                "source_quote": n.source_quote,
                "confidence": n.confidence,
                "metadata": n.metadata_json,
            }
            for n in nodes
        ],
        "edges": [
            {
                "id": e.id,
                "from_node_id": e.from_node_id,
                "to_node_id": e.to_node_id,
                "relation_type": e.relation_type,
                "weight": e.weight,
                "evidence_quote": e.evidence_quote,
            }
            for e in filtered_edges
        ],
        "cross_conflicts": [
            {
                "id": c.id,
                "title": c.title,
                "conflict_type": c.conflict_type,
                "severity": c.severity,
                "statement_a": c.statement_a,
                "source_a_ref": c.source_a_ref,
                "statement_b": c.statement_b,
                "source_b_ref": c.source_b_ref,
                "nli_contradiction_score": c.nli_contradiction_score,
                "status": c.status,
                "resolution_note": c.resolution_note,
            }
            for c in conflicts
        ],
    }


def graph_rag_retrieve(
    db: Session,
    project_id: str,
    query: str,
    viewer_role: str = "freelancer",
    top_k: int = 8,
) -> dict[str, Any]:
    """Entity-linked GraphRAG retrieval over authorized visibility-filtered Knowledge Graph nodes & edges."""
    allowed_vis = _allowed_visibilities(viewer_role)
    nodes = (
        db.query(GraphNode)
        .filter(GraphNode.project_id == project_id, GraphNode.visibility.in_(allowed_vis))
        .all()
    )
    if not nodes:
        return {"query": query, "nodes": [], "evidence_paths": [], "context_snippets": []}

    visible_ids = {n.id for n in nodes}
    node_map = {n.id: n for n in nodes}
    edges = [
        e
        for e in db.query(GraphEdge).filter(GraphEdge.project_id == project_id, GraphEdge.visibility.in_(allowed_vis)).all()
        if e.from_node_id in visible_ids and e.to_node_id in visible_ids
    ]

    adj: dict[str, list[tuple[GraphEdge, str]]] = {nid: [] for nid in visible_ids}
    for e in edges:
        adj[e.from_node_id].append((e, e.to_node_id))
        adj[e.to_node_id].append((e, e.from_node_id))

    q_toks = _content_tokens(query)
    q_stems = {t[:4] for t in q_toks if len(t) >= 4}
    q_low = (query or "").lower()
    q_emb = embedding_engine.embed_one(query) if query.strip() else []
    node_texts = [f"{n.node_type} {n.label} {n.source_quote or ''} {n.canonical_key}" for n in nodes]
    node_embs = embedding_engine.embed_batch(node_texts) if nodes else []

    type_boost_cues = {
        "timeline": ("deadline", "launch", "delivery", "date", "schedule", "timeline"),
        "budget": ("budget", "cost", "price", "rate", "fee"),
        "exclusion": ("exclude", "excluded", "without", "payment", "stripe", "checkout", "not required"),
        "responsibility": ("responsibility", "provide", "supply", "client", "owner"),
    }

    direct_scores: dict[str, float] = {}
    for idx, n in enumerate(nodes):
        n_toks = _content_tokens(f"{n.node_type} {n.label} {n.canonical_key} {n.source_quote or ''}")
        n_stems = {t[:4] for t in n_toks if len(t) >= 4}
        lex_exact = (len(q_toks & n_toks) / max(len(q_toks), 1)) if q_toks else 0.0
        lex_stem = (len(q_stems & n_stems) / max(len(q_stems), 1)) if q_stems else 0.0
        lex = max(lex_exact, 0.85 * lex_stem)
        canon_bonus = 0.25 if q_toks and any(t in n.canonical_key for t in q_toks) else 0.0
        type_bonus = 0.22 if any(c in q_low for c in type_boost_cues.get(n.node_type, ())) else 0.0
        sem = max(0.0, cosine_sim(q_emb, node_embs[idx])) if (q_emb and idx < len(node_embs)) else 0.0
        raw_score = 0.45 * lex + 0.30 * sem + canon_bonus + type_bonus
        # Structural hubs (source_doc, brief_version) do not crowd entity slots unless directly matched
        if n.node_type in {"source_doc", "brief_version"} and lex < 0.35:
            raw_score *= 0.45
        direct_scores[n.id] = round(raw_score, 4)

    # 1-hop graph propagation over non-hub semantic links
    propagated: dict[str, float] = dict(direct_scores)
    for nid, d_score in direct_scores.items():
        if d_score < 0.25:
            continue
        for edge, nbr_id in adj.get(nid, []):
            nbr = node_map.get(nbr_id)
            if nbr and nbr.node_type in {"source_doc", "brief_version"}:
                continue
            boost = round(d_score * 0.42 * min(edge.weight, 1.0), 4)
            propagated[nbr_id] = max(propagated.get(nbr_id, 0.0), boost)

    best_score = max(propagated.values(), default=0.0)
    cutoff = max(0.20, round(best_score * 0.55, 4))
    ranked_ids = [
        nid
        for nid in sorted(propagated.keys(), key=lambda x: propagated[x], reverse=True)
        if propagated[nid] >= cutoff
    ][:top_k]
    ranked_nodes = []
    evidence_paths = []
    context_snippets = []

    for nid in ranked_ids:
        n = node_map[nid]
        ranked_nodes.append(
            {
                "id": n.id,
                "node_key": n.node_key,
                "node_type": n.node_type,
                "label": n.label,
                "canonical_key": n.canonical_key,
                "status": n.status,
                "source_ref": n.source_ref,
                "source_quote": n.source_quote,
                "score": propagated[nid],
            }
        )
        context_snippets.append(
            f"[GraphDNA {n.node_type}:{n.status}] {n.label}"
            + (f' (Evidence: "{n.source_quote}" [{n.source_ref or "source"}])' if n.source_quote else "")
        )
        for edge, nbr_id in adj.get(nid, [])[:3]:
            nbr = node_map.get(nbr_id)
            if nbr:
                evidence_paths.append(
                    {
                        "from": n.label,
                        "relation": edge.relation_type,
                        "to": nbr.label,
                        "evidence_quote": edge.evidence_quote,
                    }
                )

    return {
        "query": query,
        "nodes": ranked_nodes,
        "evidence_paths": evidence_paths[:16],
        "context_snippets": context_snippets[:top_k],
    }


def resolve_cross_conflict(
    db: Session,
    project: Project,
    conflict_id: str,
    action: str,
    note: str,
    user: User,
) -> CrossDocumentConflict:
    cf = (
        db.query(CrossDocumentConflict)
        .filter(CrossDocumentConflict.id == conflict_id, CrossDocumentConflict.project_id == project.id)
        .first()
    )
    if not cf:
        raise HTTPException(status_code=404, detail="Cross-document conflict not found in this project.")
    if action not in {"resolve", "dismiss"}:
        raise HTTPException(status_code=400, detail="Action must be 'resolve' or 'dismiss'.")
    cf.status = "resolved" if action == "resolve" else "dismissed"
    cf.resolution_note = (note or "").strip()[:1000]
    cf.resolved_by_id = user.id
    cf.resolved_at = datetime.now(timezone.utc)
    log_audit(
        db,
        f"briefdna_conflict_{cf.status}",
        "cross_document_conflict",
        cf.id,
        project_id=project.id,
        user_id=user.id,
        details={"note": cf.resolution_note},
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=user.id,
        kind="conflict_updated",
        title=f"Cross-document conflict {cf.status}",
        message=f"{user.full_name} marked '{cf.title[:80]}' as {cf.status}.",
    )
    db.commit()
    db.refresh(cf)
    return cf
