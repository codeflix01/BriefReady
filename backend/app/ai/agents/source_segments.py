"""V4 Immutable Source Segmentation & Exact Backend Quotation Grounder.

Solves LLM quotation paraphrasing architecturally:
1. Splits the unmodified original source text into immutable, character-offset-indexed
   `SourceSegment` records (`SEG-001`, `SEG-002`, ...).
2. Prompts the LLM with numbered segments so it returns `segment_id` + `quote_hint`.
3. Constructs the final displayed quotation DIRECTLY from the stored immutable source on
   the backend (`original_text[start:end]`), guaranteeing 100% exact verbatim validity
   for every displayed source quote — and NEVER displaying paraphrased LLM text as a quote.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from app.ai.models.neural_models import embedding_engine
from app.ai.retrieval.rag_engine import cosine_sim


@dataclass(frozen=True)
class SourceSegment:
    source_id: str
    segment_id: str
    text: str
    start: int
    end: int
    page_number: int = 1


@dataclass
class GroundedSpan:
    quote: Optional[str]
    start: int
    end: int
    segment_id: Optional[str]
    exact_verified: bool
    grounding_method: str  # exact_verbatim | segment_clause_resolved | segment_resolved | ungrounded


STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "in", "on", "for",
    "with", "and", "or", "by", "my", "our", "your", "we", "i", "it", "should", "must",
    "will", "can", "that", "this", "from", "as", "at", "be", "need", "want",
}


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", s.lower()) if len(t) >= 2 and t not in STOPWORDS}


def build_source_segments(
    original_text: str,
    source_id: str = "SRC-001",
    page_number: int = 1,
) -> list[SourceSegment]:
    """Create immutable sentence/line source segments with exact character offsets."""
    segments: list[SourceSegment] = []
    seg_idx = 1
    for m in re.finditer(r"[^.!?\n]+(?:[.!?]+|\n|$)", original_text):
        raw = m.group(0)
        stripped = raw.strip()
        if not stripped:
            continue
        lead_ws = len(raw) - len(raw.lstrip())
        start = m.start() + lead_ws
        end = start + len(stripped)
        segments.append(
            SourceSegment(
                source_id=source_id,
                segment_id=f"SEG-{seg_idx:03d}",
                text=original_text[start:end],
                start=start,
                end=end,
                page_number=page_number,
            )
        )
        seg_idx += 1
    if not segments and original_text.strip():
        s = original_text.strip()
        idx = original_text.find(s)
        segments.append(
            SourceSegment(
                source_id=source_id,
                segment_id="SEG-001",
                text=original_text[idx : idx + len(s)],
                start=idx,
                end=idx + len(s),
                page_number=page_number,
            )
        )
    return segments


def format_segments_for_prompt(segments: list[SourceSegment]) -> str:
    """Render immutable numbered segments for LLM grounding prompts."""
    return "\n".join(f"[{seg.segment_id}] {seg.text}" for seg in segments)


def _best_clause_in_segment(seg: SourceSegment, hint: str, original_text: str) -> tuple[int, int]:
    """Find the tightest verbatim clause inside `seg` matching `hint` tokens, else full segment."""
    hint_toks = _tokens(hint)
    if not hint_toks:
        return seg.start, seg.end

    # Split segment on commas, semicolons, or ' and ' / ' but ' while keeping exact offsets
    clause_spans: list[tuple[int, int, str]] = []
    for m in re.finditer(r"[^,;\n]+", seg.text):
        raw = m.group(0)
        st = raw.strip()
        if len(st) < 4:
            continue
        lead = len(raw) - len(raw.lstrip())
        c_start = seg.start + m.start() + lead
        c_end = c_start + len(st)
        clause_spans.append((c_start, c_end, original_text[c_start:c_end]))

    if len(clause_spans) <= 1:
        return seg.start, seg.end

    best_score = 0.0
    best_span = (seg.start, seg.end)
    for c_start, c_end, c_txt in clause_spans:
        c_toks = _tokens(c_txt)
        if not c_toks:
            continue
        overlap = len(hint_toks & c_toks) / max(len(hint_toks), 1)
        if overlap > best_score:
            best_score = overlap
            best_span = (c_start, c_end)

    return best_span if best_score >= 0.45 else (seg.start, seg.end)


def ground_quote_to_source(
    original_text: str,
    segments: list[SourceSegment],
    segment_id: Optional[str] = None,
    quote_hint: Optional[str] = None,
    claim_title: str = "",
) -> GroundedSpan:
    """Resolve an LLM-cited segment/quote strictly onto an exact verbatim substring of `original_text`.

    NEVER returns a paraphrased quote. Returns `exact_verified=False` and `quote=None` if no
    genuine supporting span exists in the stored source.
    """
    hint = (quote_hint or "").strip().strip("\"'")
    seg_map = {s.segment_id.upper(): s for s in segments}
    cited_seg = seg_map.get((segment_id or "").strip().upper()) if segment_id else None

    # 1. Exact physical substring match (case-sensitive, then case-insensitive)
    if hint and len(hint) >= 2:
        idx = original_text.find(hint)
        if idx == -1:
            idx = original_text.lower().find(hint.lower())
        if idx != -1:
            exact = original_text[idx : idx + len(hint)]
            matched_seg = cited_seg or next(
                (s for s in segments if s.start <= idx and idx + len(exact) <= s.end),
                None,
            )
            return GroundedSpan(
                quote=exact,
                start=idx,
                end=idx + len(exact),
                segment_id=matched_seg.segment_id if matched_seg else None,
                exact_verified=True,
                grounding_method="exact_verbatim",
            )

    # 2. If LLM slightly paraphrased a quote, resolve strictly within the cited immutable segment
    query_for_match = f"{hint} {claim_title}".strip()
    q_toks = _tokens(query_for_match)

    if cited_seg is not None:
        seg_toks = _tokens(cited_seg.text)
        tok_overlap = len(q_toks & seg_toks) / max(len(q_toks), 1) if q_toks else 0.0
        sem_sim = 0.0
        if tok_overlap < 0.35 and query_for_match:
            sem_sim = cosine_sim(
                embedding_engine.embed_one(query_for_match),
                embedding_engine.embed_one(cited_seg.text),
            )
        if tok_overlap >= 0.30 or sem_sim >= 0.55:
            c_start, c_end = _best_clause_in_segment(cited_seg, query_for_match, original_text)
            return GroundedSpan(
                quote=original_text[c_start:c_end],
                start=c_start,
                end=c_end,
                segment_id=cited_seg.segment_id,
                exact_verified=True,
                grounding_method="segment_clause_resolved" if (c_start, c_end) != (cited_seg.start, cited_seg.end) else "segment_resolved",
            )

    # 3. Search all segments by token + semantic match when segment_id omitted or off-by-one
    if segments and query_for_match:
        q_emb = embedding_engine.embed_one(query_for_match)
        seg_embs = embedding_engine.embed_batch([s.text for s in segments])
        best_seg: Optional[SourceSegment] = None
        best_combined = 0.0
        for seg, s_emb in zip(segments, seg_embs):
            s_toks = _tokens(seg.text)
            tok_ov = len(q_toks & s_toks) / max(len(q_toks), 1) if q_toks else 0.0
            sem = cosine_sim(q_emb, s_emb)
            comb = 0.55 * tok_ov + 0.45 * sem
            if comb > best_combined:
                best_combined = comb
                best_seg = seg
        if best_seg is not None and best_combined >= 0.48:
            c_start, c_end = _best_clause_in_segment(best_seg, query_for_match, original_text)
            return GroundedSpan(
                quote=original_text[c_start:c_end],
                start=c_start,
                end=c_end,
                segment_id=best_seg.segment_id,
                exact_verified=True,
                grounding_method="segment_clause_resolved",
            )

    # 4. Cannot ground to original source -> DO NOT fabricate a quote!
    return GroundedSpan(
        quote=None,
        start=-1,
        end=-1,
        segment_id=None,
        exact_verified=False,
        grounding_method="ungrounded",
    )
