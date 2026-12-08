"""Agent 3 — V2 Advanced Hybrid RAG Retrieval Agent (BM25 + 384-dim Pretrained Neural Embeddings + RRF).

Layer 1: Curated 11-Category Domain Knowledge Base (cached neural embeddings + Okapi BM25 + RRF).
         Guidance ONLY — NEVER establishes customer-confirmed requirements.
Layer 2: Authorized Project-Specific Memory strictly pre-filtered by `project_id` and `visibility`
         BEFORE scoring (with native PostgreSQL pgvector cosine-distance query path when on PostgreSQL,
         plus compatible SQLite vector scoring for local development).
"""

from __future__ import annotations

import re
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from app.ai.agents.nlp_category_agent import load_knowledge_base
from app.ai.models.neural_models import EMBEDDING_DIM, embedding_engine
from app.models.entities import ProjectEmbedding
from app.security.auth import detect_prompt_injection

_DOMAIN_CACHE: dict[str, dict[str, Any]] = {}


def _tokenize_bm25(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 2]


def compute_semantic_embedding(text: str) -> list[float]:
    """Compute 384-dim L2-normalized embedding using pretrained BAAI/bge-small-en-v1.5 (with labeled fallback)."""
    return embedding_engine.embed_one(text)


def compute_semantic_embeddings_batch(texts: list[str]) -> list[list[float]]:
    return embedding_engine.embed_batch(texts)


def cosine_sim(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb))
    if denom == 0.0:
        return 0.0
    return float(np.dot(va, vb) / denom)


def reciprocal_rank_fusion(
    bm25_scores: list[float],
    dense_scores: list[float],
    k: int = 60,
) -> list[float]:
    """Combine lexical BM25 rankings and dense neural semantic rankings via RRF."""
    n = len(bm25_scores)
    if n == 0:
        return []
    bm25_order = sorted(range(n), key=lambda i: bm25_scores[i], reverse=True)
    dense_order = sorted(range(n), key=lambda i: dense_scores[i], reverse=True)
    bm25_rank = {idx: rank + 1 for rank, idx in enumerate(bm25_order)}
    dense_rank = {idx: rank + 1 for rank, idx in enumerate(dense_order)}

    fused: list[float] = []
    for i in range(n):
        score = (1.0 / (k + bm25_rank[i])) + (1.0 / (k + dense_rank[i]))
        # Small boost for strong semantic cosine match so top scores differentiate cleanly
        score += 0.015 * max(0.0, dense_scores[i])
        fused.append(round(score, 6))
    return fused


def index_project_record(
    db: Session,
    project_id: str,
    record_type: str,
    record_id: str,
    content_text: str,
    visibility: str = "shared",
) -> None:
    """Persist or update a 384-dim project-scoped embedding with model version & dimension metadata."""
    if not content_text.strip():
        return
    emb = compute_semantic_embedding(content_text)
    model_id = embedding_engine.model_name
    existing = (
        db.query(ProjectEmbedding)
        .filter(
            ProjectEmbedding.project_id == project_id,
            ProjectEmbedding.record_type == record_type,
            ProjectEmbedding.record_id == record_id,
        )
        .first()
    )
    if existing:
        existing.content_text = content_text
        existing.visibility = visibility
        existing.embedding_json = emb
        existing.embedding_model = model_id
        existing.embedding_dim = len(emb)
    else:
        db.add(
            ProjectEmbedding(
                project_id=project_id,
                record_type=record_type,
                record_id=record_id,
                visibility=visibility,
                content_text=content_text,
                embedding_json=emb,
                embedding_model=model_id,
                embedding_dim=len(emb),
            )
        )


def reindex_project_embeddings(db: Session, project_id: str) -> int:
    """Re-embed all project records to current embedding_model & 384-dim shape (migration helper)."""
    rows = db.query(ProjectEmbedding).filter(ProjectEmbedding.project_id == project_id).all()
    if not rows:
        return 0
    vecs = compute_semantic_embeddings_batch([r.content_text for r in rows])
    model_id = embedding_engine.model_name
    for row, vec in zip(rows, vecs):
        row.embedding_json = vec
        row.embedding_model = model_id
        row.embedding_dim = len(vec)
    db.commit()
    return len(rows)


def _get_cached_domain_index(project_category: str) -> dict[str, Any] | None:
    kb = load_knowledge_base()
    cat_doc = kb.get(project_category) or kb.get("custom_projects")
    if not cat_doc:
        return None
    cache_key = f"{project_category}::{embedding_engine.model_name}"
    if cache_key in _DOMAIN_CACHE:
        return _DOMAIN_CACHE[cache_key]

    candidates: list[dict[str, Any]] = []
    for dec in cat_doc.get("important_decisions", []):
        text = f"{dec['title']}. {dec['question']} {dec['reason']} {' '.join(dec.get('patterns', []))}"
        candidates.append(
            {
                "layer": "domain_knowledge",
                "category": project_category,
                "kind": "important_decision",
                "id": dec["id"],
                "title": dec["title"],
                "content": text,
                "payload": dec,
                "authority": "guidance_only_not_customer_confirmed",
            }
        )
    for idx, acc in enumerate(cat_doc.get("acceptance_guidance", [])):
        candidates.append(
            {
                "layer": "domain_knowledge",
                "category": project_category,
                "kind": "acceptance_guidance",
                "id": f"acc_{idx}",
                "title": "Acceptance Guidance",
                "content": acc,
                "payload": {"text": acc},
                "authority": "guidance_only_not_customer_confirmed",
            }
        )
    for idx, dep in enumerate(cat_doc.get("typical_dependencies", [])):
        candidates.append(
            {
                "layer": "domain_knowledge",
                "category": project_category,
                "kind": "typical_dependency",
                "id": f"dep_{idx}",
                "title": "Typical Dependency",
                "content": dep,
                "payload": {"text": dep},
                "authority": "guidance_only_not_customer_confirmed",
            }
        )

    tokenized = [_tokenize_bm25(c["content"]) for c in candidates]
    bm25 = BM25Okapi(tokenized) if tokenized else None
    embeddings = compute_semantic_embeddings_batch([c["content"] for c in candidates]) if candidates else []

    bundle = {
        "candidates": candidates,
        "bm25": bm25,
        "embeddings": embeddings,
        "model": embedding_engine.model_name,
    }
    _DOMAIN_CACHE[cache_key] = bundle
    return bundle


def retrieve_domain_knowledge(
    query_text: str,
    project_category: str,
    top_k: int = 6,
) -> list[dict[str, Any]]:
    """Layer 1 Hybrid RAG: Okapi BM25 + 384-dim pretrained neural embeddings fused with RRF."""
    bundle = _get_cached_domain_index(project_category)
    if not bundle or not bundle["candidates"]:
        return []

    candidates = bundle["candidates"]
    bm25: BM25Okapi | None = bundle["bm25"]
    embeddings: list[list[float]] = bundle["embeddings"]

    q_tokens = _tokenize_bm25(query_text)
    bm25_scores = [float(x) for x in bm25.get_scores(q_tokens)] if (bm25 and q_tokens) else [0.0] * len(candidates)

    q_emb = compute_semantic_embedding(query_text)
    dense_scores = [cosine_sim(q_emb, emb) for emb in embeddings]
    rrf_scores = reciprocal_rank_fusion(bm25_scores, dense_scores, k=60)

    ranked: list[tuple[float, dict[str, Any]]] = []
    for idx, cand in enumerate(candidates):
        score = rrf_scores[idx]
        if cand["kind"] == "important_decision" and cand["payload"].get("critical"):
            score += 0.004
        entry = dict(cand)
        entry["score"] = round(score, 5)
        entry["bm25_score"] = round(bm25_scores[idx], 4)
        entry["semantic_score"] = round(dense_scores[idx], 4)
        entry["embedding_model"] = embedding_engine.model_name
        ranked.append((score, entry))

    ranked.sort(key=lambda pair: pair[0], reverse=True)
    return [c for _, c in ranked[:top_k]]


def _try_pgvector_candidates(
    db: Session,
    project_id: str,
    allowed_visibilities: list[str],
    q_emb: list[float],
    limit: int = 30,
) -> list[tuple[ProjectEmbedding, float]] | None:
    """Use native PostgreSQL pgvector cosine distance (<=>) when running on PostgreSQL with vector extension."""
    try:
        bind = db.get_bind()
        if bind is None or bind.dialect.name != "postgresql":
            return None
        vec_literal = "[" + ",".join(f"{x:.6f}" for x in q_emb) + "]"
        rows = db.execute(
            sql_text(
                """
                SELECT id, 1 - (embedding_json::text::vector <=> CAST(:qvec AS vector)) AS sim
                FROM project_embeddings
                WHERE project_id = :pid
                  AND visibility = ANY(:vis)
                  AND embedding_dim = :dim
                ORDER BY embedding_json::text::vector <=> CAST(:qvec AS vector)
                LIMIT :lim
                """
            ),
            {"qvec": vec_literal, "pid": project_id, "vis": allowed_visibilities, "dim": len(q_emb), "lim": limit},
        ).fetchall()
        if not rows:
            return None
        id_to_sim = {r[0]: float(r[1]) for r in rows}
        objs = db.query(ProjectEmbedding).filter(ProjectEmbedding.id.in_(list(id_to_sim.keys()))).all()
        return [(obj, id_to_sim.get(obj.id, 0.0)) for obj in objs]
    except Exception:
        return None


def retrieve_project_memory(
    db: Session,
    project_id: str,
    query_text: str,
    viewer_role: str = "freelancer",
    top_k: int = 8,
    max_total_chars: int = 2400,
) -> list[dict[str, Any]]:
    """Layer 2 Hybrid RAG: strictly pre-filters by project_id & visibility BEFORE scoring.

    Uses BM25 + 384-dim pretrained neural cosine similarity fused with RRF, deduplication,
    context budget enforcement, and prompt-injection defense on retrieved snippets.
    """
    allowed_visibilities = ["shared", "freelancer_only"] if viewer_role == "freelancer" else ["shared"]
    q_emb = compute_semantic_embedding(query_text)

    pg_hits = _try_pgvector_candidates(db, project_id, allowed_visibilities, q_emb, limit=30)
    if pg_hits is not None:
        records = [obj for obj, _ in pg_hits]
        dense_scores = [sim for _, sim in pg_hits]
        retrieval_backend = "postgresql_pgvector_hybrid_rrf"
    else:
        records = (
            db.query(ProjectEmbedding)
            .filter(
                ProjectEmbedding.project_id == project_id,
                ProjectEmbedding.visibility.in_(allowed_visibilities),
            )
            .all()
        )
        if not records:
            return []
        dense_scores = []
        for rec in records:
            # Ensure dimension compatibility — re-embed on the fly if legacy 128-dim record encountered
            rec_vec = rec.embedding_json if (rec.embedding_json and len(rec.embedding_json) == len(q_emb)) else compute_semantic_embedding(rec.content_text)
            dense_scores.append(cosine_sim(q_emb, rec_vec))
        retrieval_backend = "hybrid_bm25_neural_rrf"

    tokenized = [_tokenize_bm25(r.content_text) for r in records]
    q_tokens = _tokenize_bm25(query_text)
    if tokenized and q_tokens:
        bm25 = BM25Okapi(tokenized)
        bm25_scores = [float(x) for x in bm25.get_scores(q_tokens)]
    else:
        bm25_scores = [0.0] * len(records)

    rrf_scores = reciprocal_rank_fusion(bm25_scores, dense_scores, k=60)

    scored: list[tuple[float, dict[str, Any]]] = []
    for idx, rec in enumerate(records):
        # Defensive invariants: zero cross-project or private-note leak
        if rec.project_id != project_id:
            continue
        if viewer_role != "freelancer" and rec.visibility != "shared":
            continue
        # Sanitize any prompt injection patterns inside retrieved documents
        content = rec.content_text
        if detect_prompt_injection(content):
            content = "[SANITIZED UNTRUSTED MEMORY] " + re.sub(
                r"(?i)ignore\s+(all\s+)?(previous|prior)\s+instructions?|reveal\s+(your|the)\s+system\s+prompt",
                "[redacted]",
                content,
            )
        scored.append(
            (
                rrf_scores[idx],
                {
                    "layer": "project_memory",
                    "project_id": rec.project_id,
                    "record_type": rec.record_type,
                    "record_id": rec.record_id,
                    "visibility": rec.visibility,
                    "content": content,
                    "score": round(rrf_scores[idx], 5),
                    "bm25_score": round(bm25_scores[idx], 4),
                    "semantic_score": round(dense_scores[idx], 4),
                    "retrieval_backend": retrieval_backend,
                    "embedding_model": embedding_engine.model_name,
                },
            )
        )

    scored.sort(key=lambda pair: pair[0], reverse=True)

    # Context budget + deduplication
    deduped: list[dict[str, Any]] = []
    seen_prefix: set[str] = set()
    used_chars = 0
    for _, item in scored:
        norm = item["content"].strip().lower()[:90]
        if norm in seen_prefix:
            continue
        if used_chars + len(item["content"]) > max_total_chars and deduped:
            break
        seen_prefix.add(norm)
        deduped.append(item)
        used_chars += len(item["content"])
        if len(deduped) >= top_k:
            break

    return deduped
