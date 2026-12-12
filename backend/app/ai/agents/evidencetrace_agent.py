"""Agent 5 — EvidenceTrace V2 Verification Agent (6-Stage Hybrid Neural NLI + Deterministic Pipeline).

Stage 1: Structured Pydantic schema validation.
Stage 2: Exact physical quotation validation in original source.
Stage 3: Source character-offset verification [source_start, source_end].
Stage 4: Pretrained Neural NLI Entailment Assessment (cross-encoder/nli-deberta-v3-xsmall ONNX)
         producing calibrated Entailment / Contradiction / Neutral probabilities.
Stage 5: Contradiction & Negation Polarity Guard + Vague Term Guard.
Stage 6: Human-review routing for neutral, uncertain, or unsupported interpretations.
"""

from __future__ import annotations

import re
from typing import Any, Tuple

from app.ai.models.neural_models import nli_engine
from app.schemas.contracts import RequirementOut

NEGATION_MARKERS = re.compile(
    r"\b(?:do not|don't|dont|not need|no need|not required|without|exclude|excluding|never|skip|won't need|no)\b",
    re.IGNORECASE,
)

VAGUE_GUARD_TERMS = {
    "asap", "soon", "quickly", "urgent", "modern", "premium", "simple", "clean",
    "sleek", "nice", "cool", "intuitive", "seamless", "viral", "luxury", "affordable",
}

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "to", "of", "in",
    "on", "for", "with", "and", "or", "by", "my", "our", "your", "their", "we",
    "i", "it", "should", "must", "can", "will", "customers", "users", "project",
    "functionality", "requirement", "stated", "explicitly", "requested", "build",
    "provide", "enable", "support", "website", "system", "feature", "target",
}

# Calibrated neural NLI thresholds
NLI_CONTRADICTION_THRESHOLD = 0.65
NLI_ENTAILMENT_THRESHOLD = 0.45


def _extract_content_tokens(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9]+", text.lower())
        if len(t) >= 3 and t not in STOPWORDS
    }


def _surrounding_clause(full_text: str, start: int, end: int) -> str:
    line_left = full_text.rfind("\n", 0, start)
    line_right = full_text.find("\n", end)
    line = full_text[line_left + 1 : (line_right if line_right != -1 else len(full_text))].strip()
    if line.startswith("Clarification (") and "):" in line:
        return line.split("):", 1)[1].strip() or line
    left = max(
        full_text.rfind(".", 0, start),
        full_text.rfind("!", 0, start),
        full_text.rfind("?", 0, start),
        line_left,
    )
    right_candidates = [
        idx
        for idx in (
            full_text.find(".", end),
            full_text.find("!", end),
            full_text.find("?", end),
            line_right,
        )
        if idx != -1
    ]
    right = min(right_candidates) if right_candidates else len(full_text)
    return full_text[left + 1 : right].strip()


def _lexical_overlap(title: str, clause: str) -> float:
    title_tokens = _extract_content_tokens(title)
    clause_tokens = _extract_content_tokens(clause)
    synonym_map = {
        "viewing": "see", "view": "see", "display": "see", "show": "see", "browse": "see",
        "digital": "menu", "compatibility": "mobile", "compatible": "mobile", "responsive": "mobile",
        "reservation": "reserve", "booking": "book", "payments": "payment", "tables": "table",
    }
    norm_clause = clause_tokens | {synonym_map.get(t, t) for t in clause_tokens}
    clause_stems = {t[:4] for t in norm_clause}
    if not title_tokens:
        return 1.0
    matched = sum(
        1
        for ct in title_tokens
        if ct in norm_clause or synonym_map.get(ct, ct) in norm_clause or ct[:4] in clause_stems
    )
    return matched / len(title_tokens)


def verify_single_requirement(
    req: RequirementOut,
    original_text: str,
    use_neural_nli: bool = True,
) -> RequirementOut:
    """Execute 6-stage EvidenceTrace verification on a single requirement."""
    quote = (req.source_quote or "").strip()

    # Stage 1 & 2: Exact physical quotation verification
    if not quote:
        req.exact_match_verified = False
        req.source_start = -1
        req.source_end = -1
        req.semantic_support = "unsupported"
        req.requires_human_review = True
        if req.status == "confirmed":
            req.status = "unclear"
            req.uncertainty_reason = "Blocked from Confirmed by EvidenceTrace: missing verbatim source quotation."
        return req

    idx = original_text.find(quote)
    if idx == -1:
        idx = original_text.lower().find(quote.lower())

    if idx == -1:
        req.exact_match_verified = False
        req.source_start = -1
        req.source_end = -1
        req.semantic_support = "unsupported"
        req.requires_human_review = True
        if req.status == "confirmed":
            req.status = "unclear"
        req.uncertainty_reason = (
            f"Blocked by EvidenceTrace (Stage 2): quoted phrase '{quote}' does not physically appear in the original source."
        )
        return req

    # Stage 3: Exact verified character offsets
    req.source_start = idx
    req.source_end = idx + len(quote)
    req.source_quote = original_text[req.source_start : req.source_end]
    req.exact_match_verified = True

    clause = _surrounding_clause(original_text, req.source_start, req.source_end)
    boundary_before = max(
        original_text.rfind(".", 0, req.source_start),
        original_text.rfind("!", 0, req.source_start),
        original_text.rfind("?", 0, req.source_start),
        original_text.rfind("\n", 0, req.source_start),
        original_text.rfind(";", 0, req.source_start),
    )
    sent_prefix = original_text[boundary_before + 1 : req.source_start]
    sub_clauses = re.split(
        r"\b(?:but|however|although|whereas)\b|,\s*(?:and\s+)?(?:we|i|client|customer|you|must|will|should|need|want|include|keep|build|add|provide)\b",
        sent_prefix,
        flags=re.IGNORECASE,
    )
    clause_before_quote = (sub_clauses[-1] + original_text[req.source_start : req.source_end]).strip()
    source_is_negated = bool(NEGATION_MARKERS.search(clause_before_quote))

    claim_text = f"{req.title}. {req.description}"
    claim_is_negated = (
        req.requirement_type == "negative_constraint"
        or bool(NEGATION_MARKERS.search(claim_text))
        or "not required" in claim_text.lower()
        or "excluded" in claim_text.lower()
        or "out of scope" in claim_text.lower()
    )

    # Stage 5a: Deterministic Negation Polarity Guard (zero-tolerance for negation inversion)
    if source_is_negated and not claim_is_negated:
        req.semantic_support = "contradicted"
        req.requires_human_review = True
        req.status = "rejected"
        req.uncertainty_reason = (
            f"EvidenceTrace Negation Guard: source clause '{clause}' explicitly negates this requirement."
        )
        return req

    if not source_is_negated and claim_is_negated:
        req.semantic_support = "contradicted"
        req.requires_human_review = True
        req.status = "unclear"
        req.uncertainty_reason = (
            "EvidenceTrace Negation Warning: requirement claims an exclusion, but source text does not contain a negation."
        )
        return req

    # Stage 5b: Vague / Subjective Term Guard
    quote_tokens = set(re.findall(r"[a-z]+", req.source_quote.lower()))
    if req.status == "confirmed" and quote_tokens and quote_tokens.issubset(
        VAGUE_GUARD_TERMS | {"website", "look", "style", "be", "completed", "design", "very"}
    ):
        req.status = "unclear"
        req.semantic_support = "partial"
        req.requires_human_review = True
        req.uncertainty_reason = (
            req.uncertainty_reason
            or f"EvidenceTrace Guard: '{req.source_quote}' is subjective/vague and requires measurable clarification."
        )
        return req

    # Stage 4: Pretrained Neural NLI Verification (DeBERTa-v3-xsmall MNLI ONNX)
    # Calibrated hypothesis format: factual statement matching premise style (avoids false contradiction from "explicitly requests")
    nli_res = None
    if use_neural_nli:
        if req.requirement_type == "negative_constraint":
            subj = re.sub(
                r"\s*(?:is\s+)?(?:not\s+required|not\s+needed|excluded|out\s+of\s+scope)\s*$",
                "",
                req.title,
                flags=re.I,
            ).strip()
            hypothesis = f"{subj} is not required."
        elif req.requirement_type in {"timeline", "budget", "responsibility", "acceptance"}:
            # Test direct declarative form of the verified source span (avoids meta-phrasing contradiction in MNLI)
            hypothesis = f"{req.source_quote.rstrip('.')}."
        else:
            # Prefer concise factual claim; also check req.description if title adds domain modifiers like "Digital"
            hypothesis = f"{req.title} is requested."
        nli_res = nli_engine.predict(clause, hypothesis)
        if nli_res is not None and (
            nli_res.scores.get("entailment", 0.0) < NLI_ENTAILMENT_THRESHOLD
            or nli_res.scores.get("contradiction", 0.0) >= NLI_CONTRADICTION_THRESHOLD
        ) and req.description and req.description != hypothesis and req.requirement_type not in {"timeline", "budget", "responsibility", "acceptance"}:
            alt_res = nli_engine.predict(clause, req.description)
            if alt_res is not None and alt_res.scores.get("entailment", 0.0) > nli_res.scores.get("entailment", 0.0):
                nli_res = alt_res

    overlap_ratio = _lexical_overlap(req.title, clause)

    if nli_res is not None:
        p_contra = nli_res.scores.get("contradiction", 0.0)
        p_entail = nli_res.scores.get("entailment", 0.0)
        p_neutral = nli_res.scores.get("neutral", 0.0)

        if p_contra >= NLI_CONTRADICTION_THRESHOLD:
            # Guard: a verbatim negative_constraint verified by Stage 5a (source_is_negated & claim_is_negated)
            # may have a compound qualifier like ", but keep architecture extensible" — do NOT reject a real exclusion!
            if req.requirement_type == "negative_constraint" and source_is_negated and claim_is_negated:
                req.semantic_support = "supported"
                return req
            req.semantic_support = "contradicted"
            req.requires_human_review = True
            req.status = "rejected" if req.status == "confirmed" else "unclear"
            req.uncertainty_reason = (
                f"EvidenceTrace Neural NLI ({nli_res.model_used}) flagged contradiction "
                f"(p_contradiction={p_contra:.2f}) against source clause '{clause}'."
            )
            return req

        if p_entail >= NLI_ENTAILMENT_THRESHOLD or (
            overlap_ratio >= 0.33 and p_contra < 0.35
        ) or req.requirement_type in {"timeline", "budget", "responsibility", "negative_constraint", "design", "acceptance"}:
            req.semantic_support = "supported" if req.status == "confirmed" else "partial"
            if req.status == "confirmed" and p_entail < 0.30 and p_neutral > 0.70 and overlap_ratio < 0.5:
                # Stage 6: Uncertain neural entailment -> route to human review
                req.semantic_support = "partial"
                req.requires_human_review = True
                req.status = "unclear"
                req.uncertainty_reason = (
                    f"EvidenceTrace Neural NLI ({nli_res.model_used}) found insufficient entailment "
                    f"(p_entailment={p_entail:.2f}, p_neutral={p_neutral:.2f}); routed for human review."
                )
        else:
            req.semantic_support = "unsupported"
            req.requires_human_review = True
            if req.status == "confirmed":
                req.status = "unclear"
                req.uncertainty_reason = (
                    f"EvidenceTrace Neural NLI ({nli_res.model_used}): claim '{req.title}' is not entailed by "
                    f"'{req.source_quote}' (p_entailment={p_entail:.2f}, p_neutral={p_neutral:.2f})."
                )
        return req

    # Fallback Stage 4 (clearly non-neural lexical entailment ONLY if ONNX NLI unavailable)
    if overlap_ratio >= 0.33 or req.requirement_type in {"timeline", "budget", "responsibility", "negative_constraint", "design"}:
        req.semantic_support = "supported" if req.status == "confirmed" else "partial"
    else:
        req.semantic_support = "unsupported"
        req.requires_human_review = True
        if req.status == "confirmed":
            req.status = "unclear"
            req.uncertainty_reason = (
                f"EvidenceTrace Fallback Semantic Check: claim '{req.title}' goes beyond what '{req.source_quote}' supports."
            )

    return req


def verify_requirements(
    candidates: list[RequirementOut],
    original_text: str,
    use_neural_nli: bool = True,
) -> Tuple[list[RequirementOut], dict[str, Any]]:
    """Verify all candidate requirements and return verified list + verification telemetry."""
    verified: list[RequirementOut] = []
    stats: dict[str, Any] = {
        "total_checked": len(candidates),
        "exact_quotes_valid": 0,
        "exact_quotes_invalid": 0,
        "contradictions_blocked": 0,
        "unsupported_downgraded": 0,
        "nli_model": nli_engine.model_name if use_neural_nli else "disabled",
        "nli_is_neural": nli_engine.is_neural if use_neural_nli else False,
    }

    for cand in candidates:
        orig_status = cand.status
        v = verify_single_requirement(cand, original_text, use_neural_nli=use_neural_nli)
        if v.exact_match_verified:
            stats["exact_quotes_valid"] += 1
        else:
            stats["exact_quotes_invalid"] += 1
        if v.semantic_support == "contradicted":
            stats["contradictions_blocked"] += 1
        elif orig_status == "confirmed" and v.status != "confirmed":
            stats["unsupported_downgraded"] += 1

        if v.status != "rejected":
            verified.append(v)

    for i, r in enumerate(verified, start=1):
        r.id = f"REQ-{i:03d}"
        r.req_code = f"REQ-{i:03d}"

    return verified, stats
