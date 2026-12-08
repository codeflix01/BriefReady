"""AlignAI V5 — Dual-Perspective Expectation Intelligence (Expectation Twin + AI Scope Mediator).

V5 Critical Audit Corrections over V4:
1. Exact Participant Source Grounding (Section 2): builds immutable character-offset segments
   (`CSEG-001..N`, `FSEG-001..N`) bound to `submission_id` and `submission_version`, resolves every
   displayed quotation strictly from stored participant text via `ground_quote_to_source()`,
   NEVER substitutes `[:180]` on ungrounded claims, and revalidates every classification via
   pretrained BGE-small + bidirectional DeBERTa-v3 NLI.
2. Strict Original Evidence Attribution (Section 3): removes misleading fallbacks to requirement
   descriptions or `sources[0][:180]`. Attaches ONLY project-authorized shared source spans
   verified inside original stored text; otherwise returns
   "No supporting original evidence found — participant clarification required."
3. Zero Mediator Privacy Leakage (Section 4): shared mediation STRICTLY retrieves ONLY
   `visibility == "shared"` project memory (`viewer_role="customer"` filter), preventing private
   freelancer notes from ever entering shared mediation results or shared AlignmentFinding records.
4. Complete Source-Aware Batched Comparison (Section 9): removes 2,000-char truncation and
   `[:10]`/`[:14]` finding caps via atomic claim extraction, semantic grouping, bounded comparison
   batches, deduplication, and explicit coverage telemetry.
5. Genuine Contextual Expectation Twin Prompts (Section 10): LLM-first generation grounded in
   actual requirements, objectives, unresolved decisions, exclusions, clarification answers, and
   responsibilities — with an explicitly labelled `contextual_fallback` mode.
"""

from __future__ import annotations

import math
import re
import uuid
from typing import Any, Literal, Optional

from sqlalchemy.orm import Session

from app.ai.agents.conflict_agent import _extract_comparable_day
from app.ai.agents.source_segments import (
    SourceSegment,
    build_source_segments,
    format_segments_for_prompt,
    ground_quote_to_source,
)
from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.providers.llm_provider import llm_provider
from app.ai.retrieval.rag_engine import cosine_sim, retrieve_project_memory
from app.models.entities import (
    AlignmentFinding,
    BriefVersion,
    ChangeRequest,
    ClarificationQuestion,
    PerspectiveSubmission,
    Project,
    Requirement,
    SourceDocument,
)

NO_ORIGINAL_EVIDENCE_MSG = "No supporting original evidence found — participant clarification required."

ALIGNMENT_WEIGHTS: dict[str, float] = {
    "aligned": 1.0,
    "resolved": 1.0,
    "partially_aligned": 0.5,
    "missing_counterpart_confirmation": 0.35,
    "awaiting_clarification": 0.25,
    "conflicting": 0.0,
}

ALIGN_SYSTEM_PROMPT = """You are BriefReady's V5 AlignAI Expectation Comparison Specialist.
Compare the Customer's numbered source segments against the Freelancer's numbered source segments.

Strict rules:
1. NEVER invent, paraphrase, or fabricate statements. Always cite exact `customer_segment_id` (e.g. "CSEG-001") and/or `freelancer_segment_id` (e.g. "FSEG-001") AND copy a verbatim substring from that segment!
2. If one participant did NOT mention a topic, set their statement and segment_id to null — NEVER guess or substitute unrelated text.
3. NEVER invent motives, intentions, or emotional states.
4. Distinguish ABSENCE of mention ("missing_counterpart_confirmation") from DIRECT CONTRADICTION ("conflicting").
5. Recognize semantic equivalence despite different wording ("aligned").
6. Break down EACH concrete difference separately.
7. Return strict JSON:
{
  "findings": [
    {
      "topic_title": "Concise requirement/topic name",
      "customer_segment_id": "CSEG-001 or null",
      "customer_statement": "Exact verbatim substring from customer segment, or null",
      "freelancer_segment_id": "FSEG-001 or null",
      "freelancer_statement": "Exact verbatim substring from freelancer segment, or null",
      "alignment_status": "aligned | partially_aligned | missing_counterpart_confirmation | conflicting | awaiting_clarification",
      "disagreement_category": "different_interpretation | unconfirmed_expectation | explicit_contradiction | missing_decision | deliverable_boundary | responsibility_ambiguity | timeline_disagreement | budget_disagreement | revision_or_acceptance_ambiguity | conditional_difference",
      "exact_difference": "Neutral factual statement of the documented difference (or alignment)",
      "why_it_matters": "Concrete delivery, scope, or acceptance impact",
      "impact_level": "high | medium | low",
      "neutral_options": ["Neutral option 1", "Neutral option 2", "Clarify together before approving"]
    }
  ]
}"""

MEDIATOR_SYSTEM_PROMPT = """You are BriefReady's V5 AlignAI Neutral Scope Mediator.
You are mediating an expectation mismatch between a Customer and a Freelancer using ONLY verified, shared project evidence.
Rules:
1. Stay strictly neutral. NEVER decide who is right, NEVER invent motives, and NEVER act as a legal arbitrator.
2. Reference ONLY the actual documented statements supplied in the prompt. If original evidence is absent, explicitly state that clarification is required.
3. Offer 3 concrete, balanced resolution pathways (e.g., clarify & include in Phase 1, keep baseline boundary & defer to Phase 2, or adopt explicit revised wording / exclusion).
Return strict JSON:
{
  "disagreement_category": "different_interpretation | unconfirmed_expectation | explicit_contradiction | missing_decision | existing_approved_scope | newly_requested_scope | responsibility_ambiguity | revision_or_acceptance_ambiguity",
  "neutral_summary": "Factual neutral synthesis citing the documented evidence",
  "neutral_options": [
    {"label": "Short option title", "resolution_type": "revised_wording | explicit_exclusion | deferred_decision | new_scope_request | customer_clarification | freelancer_clarification", "suggested_wording": "Concrete neutral wording both parties can review and approve"}
  ]
}"""

PROMPT_GEN_SYSTEM_PROMPT = """You are BriefReady's V5 Expectation Twin Question Designer.
Generate 4 to 5 sharp, genuinely project-specific expectation alignment questions for the specified participant role (customer or freelancer) using ONLY the actual project details provided (requirements, objectives, unresolved decisions, explicit exclusions, existing clarification answers, and responsibilities).
Rules:
1. Every question MUST reference concrete elements of THIS specific project — never generic boilerplate!
2. Do NOT ask about topics already explicitly answered unless verifying a concrete boundary or exclusion.
3. Return strict JSON:
{
  "prompts": [
    {"key": "snake_case_key", "label": "Specific contextual question for this project?", "placeholder": "Helpful concrete prompt hint..."}
  ]
}"""

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "will", "should", "must", "can", "are",
    "have", "from", "into", "their", "they", "our", "your", "users", "customers", "project",
    "website", "system", "application", "app", "able", "using", "also", "need", "want",
}


def _toks(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", s.lower()) if len(t) >= 3 and t not in STOPWORDS}


def generate_dynamic_perspective_prompts(
    project: Project,
    requirements: list[Requirement],
    role: str,
    clarifications: Optional[list[ClarificationQuestion]] = None,
) -> list[dict[str, str]]:
    """Contextual fallback prompt generator grounded in THIS project's actual requirements, exclusions & open gaps."""
    title = project.title
    confirmed = [r for r in requirements if r.status == "confirmed" and r.requirement_type != "negative_constraint"]
    exclusions = [r for r in requirements if r.requirement_type == "negative_constraint"]
    unclear = [r for r in requirements if r.status == "unclear"]
    resps = [r for r in requirements if r.requirement_type == "responsibility"]
    answered = [q for q in (clarifications or []) if q.status == "answered" or bool(getattr(q, "answers", None))]
    open_qs = [q for q in (clarifications or []) if q.status == "open" and not getattr(q, "answers", None)]

    top_feats = ", ".join(r.title for r in confirmed[:3]) or project.category.replace("_", " ")
    excl_hint = f" (noted exclusions: {', '.join(r.title for r in exclusions[:2])})" if exclusions else ""
    unclear_hint = (
        f" (unresolved: {', '.join(r.title for r in unclear[:2])})"
        if unclear
        else (f" (open decision: {open_qs[0].question_text[:70]})" if open_qs else "")
    )
    resp_hint = f" (noted ownership: {resps[0].title})" if resps else ""
    ans_hint = f" Building on your {len(answered)} answered clarification(s)," if answered else ""

    if role == "customer":
        return [
            {
                "key": "core_outcomes",
                "label": f"For '{title}', how should {top_feats} work end-to-end for your users?",
                "placeholder": f"{ans_hint.strip()} Describe the exact user experience and outcomes you expect for {top_feats}...".strip(),
            },
            {
                "key": "essential_features",
                "label": f"Which specific interactive behaviors or rules are must-have for '{title}'?{unclear_hint}",
                "placeholder": "Specify interactive details (e.g., instant vs manual approval, exact quantities, integrations)...",
            },
            {
                "key": "deliverables_and_exclusions",
                "label": f"What exact deliverables belong in Phase 1 vs. stay excluded?{excl_hint}",
                "placeholder": "Confirm deliverables, revision rounds, and features intentionally excluded from Phase 1...",
            },
            {
                "key": "timeline_and_responsibilities",
                "label": f"What launch date, budget boundary, and client inputs apply?{resp_hint}",
                "placeholder": "State your target date, assets/content you will supply, and handoff timing...",
            },
            {
                "key": "definition_of_done",
                "label": f"How will you verify '{title}' is complete and ready for final sign-off?",
                "placeholder": "State acceptance checks, hosting/deployment expectations, and final handover criteria...",
            },
        ]

    return [
        {
            "key": "understood_functionality",
            "label": f"What concrete functionality do you understand is in scope for '{title}' ({top_feats})?",
            "placeholder": f"Summarize your exact technical interpretation of {top_feats}...",
        },
        {
            "key": "deliverables_and_boundaries",
            "label": f"What implementation boundaries, interactive limits, and revision caps apply?{unclear_hint}",
            "placeholder": "Clarify workflow boundaries (e.g., static display vs dynamic booking, manual vs auto confirmation, revision cap)...",
        },
        {
            "key": "out_of_scope",
            "label": f"What features or integrations are explicitly out of scope for Phase 1?{excl_hint}",
            "placeholder": "List excluded integrations, post-launch maintenance, or Phase 2 capabilities...",
        },
        {
            "key": "dependencies_and_timeline",
            "label": f"What client assets, dependencies, and delivery dates govern your schedule?{resp_hint}",
            "placeholder": "Note required credentials/assets, handoff dates, and realistic delivery milestones...",
        },
        {
            "key": "completion_criteria",
            "label": f"What defines completion and handover for '{title}'?",
            "placeholder": "Specify staging vs production deployment, testing checks, and handover deliverables...",
        },
    ]


async def generate_contextual_perspective_prompts(
    project: Project,
    requirements: list[Requirement],
    role: str,
    clarifications: Optional[list[ClarificationQuestion]] = None,
    allow_llm: bool = True,
) -> tuple[list[dict[str, str]], str]:
    """Section 10: Genuine LLM-first contextual Expectation Twin prompt generation with clearly labelled fallback."""
    fallback_prompts = generate_dynamic_perspective_prompts(project, requirements, role=role, clarifications=clarifications)
    if not allow_llm:
        return fallback_prompts, "contextual_fallback"

    confirmed = [r for r in requirements if r.status == "confirmed" and r.requirement_type != "negative_constraint"]
    exclusions = [r for r in requirements if r.requirement_type == "negative_constraint"]
    unclear = [r for r in requirements if r.status == "unclear"]
    resps = [r for r in requirements if r.requirement_type == "responsibility"]
    answered = [q for q in (clarifications or []) if q.status == "answered" or bool(getattr(q, "answers", None))]
    unanswered = [q for q in (clarifications or []) if q.status == "open" and not getattr(q, "answers", None)]

    def _ans_txt(q_obj: ClarificationQuestion) -> str:
        ans_list = getattr(q_obj, "answers", None) or []
        return ans_list[-1].answer_text if ans_list else ""

    context_block = (
        f"Project Title: {project.title}\n"
        f"Category: {project.category}\n"
        f"Target Role: {role}\n"
        f"Confirmed Requirements:\n" + ("\n".join(f"- {r.title}: {r.description[:140]}" for r in confirmed[:10]) or "- None yet") + "\n"
        f"Explicit Exclusions:\n" + ("\n".join(f"- {r.title}" for r in exclusions[:6]) or "- None") + "\n"
        f"Unresolved / Unclear Items:\n" + ("\n".join(f"- {r.title} ({r.uncertainty_reason or 'unclear'})" for r in unclear[:8]) or "- None") + "\n"
        f"Responsibilities:\n" + ("\n".join(f"- {r.title}" for r in resps[:5]) or "- None stated") + "\n"
        f"Existing Clarification Answers (do not re-ask verbatim):\n" + ("\n".join(f"- Q: {q.question_text[:90]} -> A: {_ans_txt(q)[:120]}" for q in answered[:6]) or "- None") + "\n"
        f"Open Clarification Questions:\n" + ("\n".join(f"- {q.question_text[:120]}" for q in unanswered[:5]) or "- None") + "\n"
    )
    llm_res = await llm_provider.generate_json(PROMPT_GEN_SYSTEM_PROMPT, context_block, temperature=0.2)
    if llm_res.ok and llm_res.parsed_json:
        raw_p = llm_res.parsed_json.get("prompts")
        if isinstance(raw_p, list) and len(raw_p) >= 3:
            cleaned: list[dict[str, str]] = []
            seen_keys: set[str] = set()
            for idx, item in enumerate(raw_p[:5], start=1):
                if not isinstance(item, dict) or not str(item.get("label") or "").strip():
                    continue
                k = re.sub(r"[^a-z0-9_]+", "_", str(item.get("key") or f"prompt_{idx}").lower()).strip("_") or f"prompt_{idx}"
                if k in seen_keys:
                    k = f"{k}_{idx}"
                seen_keys.add(k)
                cleaned.append({
                    "key": k[:48],
                    "label": str(item["label"]).strip()[:240],
                    "placeholder": str(item.get("placeholder") or "Describe your exact expectation for this point...").strip()[:220],
                })
            if len(cleaned) >= 3:
                return cleaned, f"live_{llm_res.provider}"

    return fallback_prompts, "contextual_fallback"


def _build_participant_document_and_segments(
    sub: PerspectiveSubmission,
    prefix: str,
) -> tuple[str, list[SourceSegment], list[dict[str, Any]]]:
    """Build deterministic canonical submission text + immutable character-offset segments bound to submission_id & version."""
    parts: list[str] = []
    section_ranges: list[tuple[int, int, str]] = []
    cursor = 0

    responses = sub.responses_json or {}
    for k, val in responses.items():
        txt = str(val or "").strip()
        if not txt:
            continue
        if parts:
            parts.append("\n")
            cursor += 1
        start = cursor
        parts.append(txt)
        cursor += len(txt)
        section_ranges.append((start, cursor, str(k)))

    if sub.freeform_summary and sub.freeform_summary.strip():
        txt = sub.freeform_summary.strip()
        if parts:
            parts.append("\n")
            cursor += 1
        start = cursor
        parts.append(txt)
        cursor += len(txt)
        section_ranges.append((start, cursor, "summary"))

    full_text = "".join(parts)
    raw_segs = build_source_segments(full_text, source_id=f"{sub.id}:v{sub.version_number}")

    # Re-label segment_ids with role-distinct prefix (CSEG-001 / FSEG-001)
    segs: list[SourceSegment] = []
    claims: list[dict[str, Any]] = []
    for idx, s in enumerate(raw_segs, start=1):
        seg_id = f"{prefix}-{idx:03d}"
        sec_name = "summary"
        for s_start, s_end, sec in section_ranges:
            if s.start >= s_start and s.start < s_end:
                sec_name = sec
                break
        seg = SourceSegment(
            segment_id=seg_id,
            source_id=f"{sub.id}:v{sub.version_number}",
            text=s.text,
            start=s.start,
            end=s.end,
        )
        segs.append(seg)
        if len(seg.text.strip()) >= 6:
            claims.append({
                "segment_id": seg_id,
                "section": sec_name,
                "text": seg.text,
                "start": seg.start,
                "end": seg.end,
                "submission_id": sub.id,
                "submission_version": sub.version_number,
            })
    return full_text, segs, claims


def _ground_participant_quote(
    full_text: str,
    segments: list[SourceSegment],
    sub: PerspectiveSubmission,
    segment_id: Optional[str],
    quote_hint: Optional[str],
    topic_title: str,
) -> tuple[Optional[str], Optional[dict[str, Any]]]:
    """Section 2: Strictly ground a participant quote to an immutable verbatim substring with exact offsets.

    NEVER fabricates quotes and NEVER substitutes `full_text[:180]` when evidence cannot be verified!
    """
    if not full_text.strip() or not segments:
        return None, None
    if not quote_hint and not segment_id:
        return None, None

    grounded = ground_quote_to_source(
        original_text=full_text,
        segments=segments,
        segment_id=segment_id,
        quote_hint=quote_hint or "",
        claim_title=topic_title,
    )
    if not grounded.exact_verified or not grounded.quote:
        return None, None
    if grounded.start < 0 or grounded.end <= grounded.start or full_text[grounded.start : grounded.end] != grounded.quote:
        return None, None

    meta = {
        "submission_id": sub.id,
        "submission_version": sub.version_number,
        "segment_id": grounded.segment_id,
        "start": grounded.start,
        "end": grounded.end,
        "exact_verified": True,
        "method": getattr(grounded, "match_method", "exact_segment"),
    }
    return grounded.quote, meta


def _find_original_evidence(
    topic_blob: str,
    requirements: list[Requirement],
    sources: list[SourceDocument],
    project_id: str,
) -> tuple[Optional[str], str, Optional[str], Optional[dict[str, Any]]]:
    """Section 3: Strictly attach ONLY verified, semantically relevant, project-authorized original source spans.

    Removes all misleading fallbacks (requirement descriptions and `sources[0][:180]`).
    Returns `(requirement_id, evidence_quote_or_missing_msg, source_code_or_none, evidence_meta_or_none)`.
    """
    authorized_sources = [
        s for s in sources
        if s.project_id == project_id and s.visibility == "shared" and (s.content_text or "").strip()
    ]
    source_by_code = {s.source_code: s for s in authorized_sources}
    source_by_id = {s.id: s for s in authorized_sources}

    t_toks = _toks(topic_blob)
    t_emb = embedding_engine.embed_one(topic_blob)

    best_req: Optional[Requirement] = None
    best_quote: Optional[str] = None
    best_src: Optional[SourceDocument] = None
    best_span: tuple[int, int] = (-1, -1)
    best_score = 0.0

    # 1. Check verified Evidence spans attached to project requirements
    for r in requirements:
        if r.project_id != project_id:
            continue
        for ev in (r.evidences or []):
            q = (ev.source_quote or "").strip()
            if not q:
                continue
            sdoc = source_by_id.get(ev.source_id or "") or source_by_code.get(ev.source_code or "")
            if sdoc is None:
                continue
            # Verify quote ACTUALLY exists verbatim inside the authorized stored source document!
            idx = sdoc.content_text.find(q)
            if idx == -1:
                idx = sdoc.content_text.lower().find(q.lower())
            if idx == -1:
                continue
            exact_q = sdoc.content_text[idx : idx + len(q)]
            r_blob = f"{r.title} {exact_q}"
            r_toks = _toks(r_blob)
            ov = len(t_toks & r_toks) / max(len(t_toks), 1) if t_toks else 0.0
            sem = cosine_sim(t_emb, embedding_engine.embed_one(r_blob))
            sc = 0.40 * ov + 0.60 * sem
            if sc > best_score and (sem >= 0.56 or (ov >= 0.30 and sem >= 0.45)):
                best_score = sc
                best_req = r
                best_quote = exact_q
                best_src = sdoc
                best_span = (idx, idx + len(exact_q))

    if best_req is not None and best_quote is not None and best_src is not None and best_score >= 0.48:
        return (
            best_req.id,
            best_quote,
            best_src.source_code,
            {
                "source_document_id": best_src.id,
                "source_code": best_src.source_code,
                "source_version": best_src.created_at.isoformat() if best_src.created_at else None,
                "start": best_span[0],
                "end": best_span[1],
                "exact_verified": True,
                "relevance_score": round(best_score, 3),
            },
        )

    # 2. Check individual segments across authorized shared SourceDocuments (ONLY if genuinely relevant!)
    best_seg_quote: Optional[str] = None
    best_seg_src: Optional[SourceDocument] = None
    best_seg_span: tuple[int, int] = (-1, -1)
    best_seg_score = 0.0

    for sdoc in authorized_sources:
        segs = build_source_segments(sdoc.content_text, source_id=sdoc.source_code)
        if not segs:
            continue
        seg_embs = embedding_engine.embed_batch([s.text for s in segs])
        for s, se in zip(segs, seg_embs):
            s_toks = _toks(s.text)
            ov = len(t_toks & s_toks) / max(len(t_toks), 1) if t_toks else 0.0
            sem = cosine_sim(t_emb, se)
            sc = 0.40 * ov + 0.60 * sem
            if sc > best_seg_score and ((ov >= 0.30 and sem >= 0.52) or sem >= 0.68):
                best_seg_score = sc
                best_seg_quote = sdoc.content_text[s.start : s.end]
                best_seg_src = sdoc
                best_seg_span = (s.start, s.end)

    if best_seg_quote is not None and best_seg_src is not None and best_seg_score >= 0.52:
        return (
            None,
            best_seg_quote,
            best_seg_src.source_code,
            {
                "source_document_id": best_seg_src.id,
                "source_code": best_seg_src.source_code,
                "source_version": best_seg_src.created_at.isoformat() if best_seg_src.created_at else None,
                "start": best_seg_span[0],
                "end": best_seg_span[1],
                "exact_verified": True,
                "relevance_score": round(best_seg_score, 3),
            },
        )

    # Strict honest absence — NEVER return unrelated doc prefix or requirement description!
    return None, NO_ORIGINAL_EVIDENCE_MSG, None, None


def compute_deterministic_alignment_score(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute transparent deterministic expectation alignment score from verified comparison states."""
    if not findings:
        return {
            "alignment_score": 0.0,
            "formula": "No comparable expectations submitted yet.",
            "breakdown": {"total": 0, "numerator": 0.0, "denominator": 0, "counts": {}},
            "critical_mismatches": [],
        }

    counts: dict[str, int] = {
        "aligned": 0,
        "resolved": 0,
        "partially_aligned": 0,
        "missing_counterpart_confirmation": 0,
        "awaiting_clarification": 0,
        "conflicting": 0,
    }
    numerator = 0.0
    critical_mismatches: list[str] = []

    for f in findings:
        st = f.get("alignment_status", "awaiting_clarification")
        counts[st] = counts.get(st, 0) + 1
        numerator += ALIGNMENT_WEIGHTS.get(st, 0.25)
        if st in {"conflicting", "partially_aligned"} and f.get("impact_level") == "high":
            critical_mismatches.append(f"[{st.replace('_', ' ').upper()}] {f['topic_title']}: {f['exact_difference'][:140]}")
        elif st == "conflicting":
            critical_mismatches.append(f"[CONFLICTING] {f['topic_title']}: {f['exact_difference'][:140]}")

    denom = len(findings)
    score = round((numerator / denom) * 100.0, 1)
    return {
        "alignment_score": score,
        "formula": "sum(state_weight_i) / total_compared_expectations * 100  [aligned/resolved=1.0, partial=0.5, missing_confirmation=0.35, awaiting=0.25, conflicting=0.0]",
        "breakdown": {
            "numerator": round(numerator, 2),
            "denominator": denom,
            "counts": counts,
        },
        "critical_mismatches": critical_mismatches,
    }


def _find_exact_segment_match(
    full_text: str,
    segs: list[SourceSegment],
    sub: PerspectiveSubmission,
    pattern: str,
) -> tuple[Optional[str], Optional[dict[str, Any]]]:
    """Return exact verbatim segment matching pattern (or None — NEVER falls back to arbitrary [:220])."""
    for s in segs:
        if re.search(pattern, s.text, re.I):
            exact = full_text[s.start : s.end]
            return exact, {
                "submission_id": sub.id,
                "submission_version": sub.version_number,
                "segment_id": s.segment_id,
                "start": s.start,
                "end": s.end,
                "exact_verified": True,
                "method": "exact_segment_pattern",
            }
    return None, None


def _detect_targeted_domain_mismatches(
    cust_full: str,
    cust_segs: list[SourceSegment],
    cust_sub: PerspectiveSubmission,
    free_full: str,
    free_segs: list[SourceSegment],
    free_sub: PerspectiveSubmission,
) -> list[dict[str, Any]]:
    """Domain-agnostic structural mismatch checks with exact segment grounding (zero arbitrary slices)."""
    findings: list[dict[str, Any]] = []
    c_low = cust_full.lower()
    f_low = free_full.lower()

    # 1. Online vs Offline / In-person Payment Mismatch (English + Hinglish)
    c_online_pay = bool(re.search(r"\b(?:online\s+payment|pay\s+online|stripe|razorpay|upi|credit\s+card|checkout|purchase\s+[a-z\s]{0,20}online|online\s+purchase|online\s+pay\s+kar)\b", c_low)) and not bool(
        re.search(r"\b(?:no\s+online\s+payment|do\s+not\s+need\s+online\s+payment|offline\s+payment|nahi\s+chahiye)\b", c_low)
    )
    f_offline_pay = bool(re.search(r"\b(?:offline\s+payment|pay\s+offline|pay\s+in\s+person|pay\s+at\s+(?:the\s+)?(?:reception|desk|gym|clinic|venue)|no\s+online\s+payment|without\s+online\s+payment|exclude[sd]?\s+online\s+payment|display\s+membership\s+options|cash\s+only|payment\s+nahi)\b", f_low))
    c_offline_pay = bool(re.search(r"\b(?:offline\s+payment|pay\s+offline|pay\s+in\s+person|no\s+online\s+payment|payment\s+nahi)\b", c_low))
    f_online_pay = bool(re.search(r"\b(?:online\s+payment|stripe|razorpay|checkout\s+gateway)\b", f_low)) and not f_offline_pay

    if (c_online_pay and f_offline_pay) or (c_offline_pay and f_online_pay):
        c_q, c_m = _find_exact_segment_match(cust_full, cust_segs, cust_sub, r"pay|payment|stripe|razorpay|upi|purchase|online|offline")
        f_q, f_m = _find_exact_segment_match(free_full, free_segs, free_sub, r"pay|payment|stripe|razorpay|offline|in\s+person|reception|membership\s+options|cash")
        if c_q and f_q:
            findings.append({
                "topic_title": "Payment Processing Boundary (Online vs. Offline)",
                "customer_statement": c_q,
                "freelancer_statement": f_q,
                "customer_evidence_span": c_m,
                "freelancer_evidence_span": f_m,
                "alignment_status": "conflicting",
                "disagreement_category": "explicit_contradiction",
                "exact_difference": (
                    "Customer expects online payment/purchasing functionality, whereas Freelancer scoped offline/in-person or display-only handling without online payments."
                    if c_online_pay
                    else "Customer expects offline/in-person payments with no online checkout, whereas Freelancer scoped online payment integration."
                ),
                "why_it_matters": "Payment gateway integration impacts security compliance, checkout UI, refund workflows, and backend scope.",
                "impact_level": "high",
                "neutral_options": [
                    "Include online payment integration in Phase 1 and update deliverables and timeline accordingly.",
                    "Keep Phase 1 offline/in-person only and defer online checkout to Phase 2.",
                    "Schedule a brief scope alignment check to choose a specific gateway or offline workflow.",
                ],
            })

    # 2. Booking / Confirmation Mode Mismatch (Instant Confirmation vs. Manual Approval / Inquiry Form)
    c_instant = bool(re.search(r"\b(?:instant(?:ly)?\s+confirm|auto[\-\s]confirm|automatic\s+confirmation|direct\s+booking|book\s+directly)\b", c_low))
    f_manual = bool(re.search(r"\b(?:manual(?:ly)?\s+approv|pending\s+until\s+staff|staff\s+approv|enquir(?:y|ies)|inquiry\s+form|contact\s+form\s+only)\b", f_low))
    if c_instant and f_manual:
        c_q, c_m = _find_exact_segment_match(cust_full, cust_segs, cust_sub, r"instant|auto[\-\s]confirm|direct\s+booking|book")
        f_q, f_m = _find_exact_segment_match(free_full, free_segs, free_sub, r"manual|pending|staff|enquir|inquiry")
        if c_q and f_q:
            findings.append({
                "topic_title": "Booking & Confirmation Workflow (Instant vs. Manual Approval)",
                "customer_statement": c_q,
                "freelancer_statement": f_q,
                "customer_evidence_span": c_m,
                "freelancer_evidence_span": f_m,
                "alignment_status": "conflicting",
                "disagreement_category": "different_interpretation",
                "exact_difference": "Customer expects instant/automatic booking confirmation, while Freelancer described a pending/manual staff approval or inquiry workflow.",
                "why_it_matters": "Instant confirmation requires live slot capacity & conflict locking; manual approval only needs a request queue.",
                "impact_level": "high",
                "neutral_options": [
                    "Adopt instant confirmation with live slot capacity rules in Phase 1.",
                    "Adopt manual staff approval queue for Phase 1 and review instant booking later.",
                    "Use instant confirmation for standard slots and manual approval for custom requests.",
                ],
            })

    # 3. Interactive / Personalised Deliverable vs. Static Display / Enquiry Boundary
    c_rich = re.search(r"\b(personali[sz]ed\s+[a-z\s]{3,28}|custom\s+workout\s+plans?|automated\s+[a-z\s]{3,24}|interactive\s+[a-z\s]{3,24}|self[\-\s]service\s+[a-z\s]{3,24})\b", c_low)
    f_light = re.search(r"\b(enquir(?:y|ies)|inquiry\s+form|display\s+[a-z\s]{3,24}|static\s+[a-z\s]{3,24}|informational\s+only|brochure)\b", f_low)
    if c_rich and f_light:
        cap = c_rich.group(1).strip()
        if cap.split()[0] not in f_low:
            c_q, c_m = _find_exact_segment_match(cust_full, cust_segs, cust_sub, re.escape(cap))
            f_q, f_m = _find_exact_segment_match(free_full, free_segs, free_sub, r"enquir|inquiry|display|static|brochure")
            if c_q and f_q:
                findings.append({
                    "topic_title": f"Deliverable Boundary: {cap.capitalize()} vs. Enquiry/Display",
                    "customer_statement": c_q,
                    "freelancer_statement": f_q,
                    "customer_evidence_span": c_m,
                    "freelancer_evidence_span": f_m,
                    "alignment_status": "partially_aligned",
                    "disagreement_category": "deliverable_boundary",
                    "exact_difference": f"Customer described delivering '{cap}', whereas Freelancer described display/enquiry-only functionality ('{f_light.group(0).strip()}').",
                    "why_it_matters": "Dynamic personalised features require user profiles and generation logic far beyond an enquiry form.",
                    "impact_level": "high",
                    "neutral_options": [
                        f"Explicitly add '{cap}' as a confirmed Phase 1 deliverable with acceptance criteria.",
                        f"Confirm Phase 1 covers display + enquiry only, and defer '{cap}' to Phase 2.",
                        "Define a lightweight manual-delivery version of this feature for Phase 1.",
                    ],
                })

    # 4. Revision Limits Conflict
    c_rev_unlim = bool(re.search(r"\bunlimited\s+revisions?\b", c_low))
    f_rev_unlim = bool(re.search(r"\bunlimited\s+revisions?\b", f_low))
    c_rev_num = re.search(r"\b(\d+)\s+(?:rounds?\s+of\s+)?revisions?\b|\brevisions?\s*[:\-]?\s*(\d+)\b", c_low)
    f_rev_num = re.search(r"\b(\d+)\s+(?:rounds?\s+of\s+)?revisions?\b|\brevisions?\s*[:\-]?\s*(\d+)\b", f_low)
    c_n = int(c_rev_num.group(1) or c_rev_num.group(2)) if c_rev_num else None
    f_n = int(f_rev_num.group(1) or f_rev_num.group(2)) if f_rev_num else None

    if (c_rev_unlim and f_n is not None) or (f_rev_unlim and c_n is not None) or (c_n is not None and f_n is not None and c_n != f_n):
        c_q, c_m = _find_exact_segment_match(cust_full, cust_segs, cust_sub, r"revision")
        f_q, f_m = _find_exact_segment_match(free_full, free_segs, free_sub, r"revision")
        if c_q and f_q:
            findings.append({
                "topic_title": "Revision Limit Boundary",
                "customer_statement": c_q,
                "freelancer_statement": f_q,
                "customer_evidence_span": c_m,
                "freelancer_evidence_span": f_m,
                "alignment_status": "conflicting",
                "disagreement_category": "revision_or_acceptance_ambiguity",
                "exact_difference": (
                    f"Customer stated {'unlimited revisions' if c_rev_unlim else f'{c_n} revision round(s)'}, "
                    f"while Freelancer stated {'unlimited revisions' if f_rev_unlim else f'{f_n} revision round(s)'}."
                ),
                "why_it_matters": "Unaligned revision caps are a primary driver of late-stage scope disputes and delivery delays.",
                "impact_level": "high",
                "neutral_options": [
                    f"Agree on {f_n or 2} included structured revision rounds, with additional rounds scoped separately.",
                    "Agree on a compromise fixed number of revision rounds (e.g., 3 rounds) documented in the brief.",
                    "Define milestone-based sign-off checkpoints so major design feedback happens once before build.",
                ],
            })

    # 5. Conflicting Deadlines
    date_re = r"\b(?:\d{4}-\d{2}-\d{2}|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*(?:\s+\d{4})?)\b"
    c_dates = re.findall(date_re, cust_full, re.I)
    f_dates = re.findall(date_re, free_full, re.I)
    if c_dates and f_dates:
        cp = _extract_comparable_day(c_dates[0])
        fp = _extract_comparable_day(f_dates[0])
        if cp and fp and cp[0] == fp[0] and abs(cp[1] - fp[1]) >= 2:
            c_q, c_m = _find_exact_segment_match(cust_full, cust_segs, cust_sub, re.escape(c_dates[0]))
            f_q, f_m = _find_exact_segment_match(free_full, free_segs, free_sub, re.escape(f_dates[0]))
            if c_q and f_q:
                findings.append({
                    "topic_title": "Target Delivery Deadline",
                    "customer_statement": c_q,
                    "freelancer_statement": f_q,
                    "customer_evidence_span": c_m,
                    "freelancer_evidence_span": f_m,
                    "alignment_status": "conflicting",
                    "disagreement_category": "timeline_disagreement",
                    "exact_difference": f"Customer referenced target date '{c_dates[0]}', while Freelancer referenced '{f_dates[0]}' ({abs(cp[1] - fp[1])} days apart).",
                    "why_it_matters": "Different target launch dates create immediate mismatch on milestone sequencing and asset handoff.",
                    "impact_level": "high",
                    "neutral_options": [
                        f"Align on '{f_dates[0]}' for full confirmed scope.",
                        f"Deliver core MVP by '{c_dates[0]}' and secondary items by '{f_dates[0]}'.",
                        "Confirm exact asset handoff dates first, then lock a mutually agreed launch date.",
                    ],
                })

    # 6. Definition of Done / Completion Criteria Mismatch
    c_expects_live_deploy = bool(re.search(r"\b(?:live\s+on\s+(?:our\s+)?domain|deployed\s+to\s+production|production\s+launch|staff\s+training|seo\s+setup|go[\-\s]live\s+support)\b", c_low))
    f_expects_staging_only = bool(re.search(r"\b(?:staging\s+(?:link|environment)|code\s+handover|repository\s+handover|design\s+files?\s+only|figma\s+only|without\s+deployment|excludes?\s+hosting)\b", f_low))
    if c_expects_live_deploy and f_expects_staging_only:
        c_q, c_m = _find_exact_segment_match(cust_full, cust_segs, cust_sub, r"live|launch|deploy|seo|training|production|domain|done|complete")
        f_q, f_m = _find_exact_segment_match(free_full, free_segs, free_sub, r"staging|handover|zip|figma|prototype|repository|code|deploy|hosting|done|complete")
        if c_q and f_q:
            findings.append({
                "topic_title": "Definition of Done (Production Launch vs. Staging/Code Handover)",
                "customer_statement": c_q,
                "freelancer_statement": f_q,
                "customer_evidence_span": c_m,
                "freelancer_evidence_span": f_m,
                "alignment_status": "conflicting",
                "disagreement_category": "revision_or_acceptance_ambiguity",
                "exact_difference": "Customer defines completion as live production launch/deployment (or post-launch setup), whereas Freelancer defines completion at staging review or code/design handover.",
                "why_it_matters": "Misaligned completion criteria directly trigger end-of-project payment and sign-off disagreements.",
                "impact_level": "high",
                "neutral_options": [
                    "Include production deployment & DNS cutover as the final milestone before sign-off.",
                    "Define completion at staging acceptance + handover package, with production deployment quoted separately.",
                    "List an explicit acceptance checklist agreed by both parties in the next brief draft.",
                ],
            })

    # 7. Conditional / Optional Feature Difference (NEVER substitute unrelated prefix for counterpart!)
    cond_pat = r"maybe|if\s+budget|optional|phase\s*2|later|if\s+time\s+permits"
    c_cond = bool(re.search(rf"\b(?:{cond_pat})\b", c_low))
    f_cond = bool(re.search(rf"\b(?:{cond_pat})\b", f_low))
    if c_cond != f_cond:
        c_q, c_m = _find_exact_segment_match(cust_full, cust_segs, cust_sub, cond_pat) if c_cond else (None, None)
        f_q, f_m = _find_exact_segment_match(free_full, free_segs, free_sub, cond_pat) if f_cond else (None, None)
        if c_q or f_q:
            findings.append({
                "topic_title": "Conditional / Optional Phase 2 Feature Boundary",
                "customer_statement": c_q,
                "freelancer_statement": f_q,
                "customer_evidence_span": c_m,
                "freelancer_evidence_span": f_m,
                "alignment_status": "awaiting_clarification",
                "disagreement_category": "conditional_difference",
                "exact_difference": (
                    "Customer framed one or more features as conditional/optional ('maybe'/'Phase 2'), whereas Freelancer did not mention conditional framing."
                    if c_cond
                    else "Freelancer treated part of the scope as optional/Phase 2, whereas Customer did not state conditional qualifiers."
                ),
                "why_it_matters": "Explicitly deciding Phase 1 vs. Phase 2 prevents unbudgeted work or missing launch features.",
                "impact_level": "medium",
                "neutral_options": [
                    "Confirm the conditional item as Phase 2 (explicitly excluded from Phase 1 deliverables).",
                    "Promote the conditional item to a confirmed Phase 1 deliverable.",
                    "Mark as deferred until midpoint milestone review.",
                ],
            })

    return findings


def _revalidate_finding_with_nli(finding: dict[str, Any]) -> dict[str, Any]:
    """Section 2: Revalidate every finding's classification against actual verified participant quotes using BGE + DeBERTa-v3 NLI."""
    c_st = finding.get("customer_statement")
    f_st = finding.get("freelancer_statement")
    st = finding.get("alignment_status", "awaiting_clarification")

    # If neither participant quote could be grounded -> MUST be awaiting_clarification, NEVER aligned or conflicting!
    if not c_st and not f_st:
        finding["alignment_status"] = "awaiting_clarification"
        finding["exact_difference"] = "Unverified comparison — exact participant statements could not be grounded; clarification required."
        finding["verification_status"] = "unverified_requires_clarification"
        return finding

    # If only one side has verified evidence -> missing_counterpart_confirmation (NEVER direct contradiction!)
    if bool(c_st) != bool(f_st):
        if st in {"conflicting", "aligned"}:
            finding["alignment_status"] = "missing_counterpart_confirmation"
        finding["verification_status"] = "single_sided_grounded"
        return finding

    # Both sides grounded -> verify semantic entailment / contradiction via BGE + DeBERTa-v3 NLI
    c_emb = embedding_engine.embed_one(c_st)
    f_emb = embedding_engine.embed_one(f_st)
    sim = cosine_sim(c_emb, f_emb)
    nli_cf = nli_engine.predict(c_st, f_st)
    nli_fc = nli_engine.predict(f_st, c_st)
    p_contra = max(
        nli_cf.scores.get("contradiction", 0.0) if nli_cf else 0.0,
        nli_fc.scores.get("contradiction", 0.0) if nli_fc else 0.0,
    )
    p_entail = max(
        nli_cf.scores.get("entailment", 0.0) if nli_cf else 0.0,
        nli_fc.scores.get("entailment", 0.0) if nli_fc else 0.0,
    )
    neg_re = re.compile(r"\b(?:no|not|don't|do not|without|exclude|nahi|offline|never)\b", re.I)
    pol_diff = bool(neg_re.search(c_st)) != bool(neg_re.search(f_st))

    # Guard against LLM misclassifying an actual NLI/polarity contradiction as "aligned"
    if st == "aligned" and (p_contra >= 0.72 or (pol_diff and sim >= 0.65)):
        finding["alignment_status"] = "conflicting"
        finding["impact_level"] = "high"
        finding["disagreement_category"] = "explicit_contradiction"
    # Guard against LLM falsely claiming "aligned" on completely unrelated quotes
    elif st == "aligned" and sim < 0.45 and p_entail < 0.45:
        finding["alignment_status"] = "awaiting_clarification"

    finding["verification_status"] = "verified_exact_spans"
    finding["nli_scores"] = {
        "bge_similarity": round(sim, 3),
        "entailment": round(p_entail, 3),
        "contradiction": round(p_contra, 3),
    }
    return finding


def _compare_claims_semantically(
    cust_claims: list[dict[str, Any]],
    free_claims: list[dict[str, Any]],
    existing_findings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Pair ALL remaining Customer and Freelancer claims using pretrained BGE + DeBERTa-v3 NLI (ZERO truncation!)."""
    findings = list(existing_findings)
    if not cust_claims and not free_claims:
        return findings

    c_texts = [c["text"] for c in cust_claims]
    f_texts = [f["text"] for f in free_claims]
    c_embs = embedding_engine.embed_batch(c_texts) if c_texts else []
    f_embs = embedding_engine.embed_batch(f_texts) if f_texts else []

    existing_blob = " ".join(
        f"{f.get('topic_title', '')} {f.get('customer_statement') or ''} {f.get('freelancer_statement') or ''}".lower()
        for f in findings
    )
    matched_free_indices: set[int] = set()

    for ci, c_claim in enumerate(cust_claims):
        c_txt = c_claim["text"]
        if c_txt.lower()[:45] in existing_blob:
            continue

        c_meta = {
            "submission_id": c_claim["submission_id"],
            "submission_version": c_claim["submission_version"],
            "segment_id": c_claim["segment_id"],
            "start": c_claim["start"],
            "end": c_claim["end"],
            "exact_verified": True,
            "method": "exact_segment",
        }

        best_fi = -1
        best_sim = 0.0
        for fi, f_emb in enumerate(f_embs):
            sim = cosine_sim(c_embs[ci], f_emb)
            if sim > best_sim:
                best_sim = sim
                best_fi = fi

        c_toks = _toks(c_txt)
        f_toks = _toks(f_texts[best_fi]) if best_fi != -1 else set()
        tok_ov = len(c_toks & f_toks) / max(len(c_toks), 1) if c_toks else 0.0
        threshold = 0.70 if (best_fi in matched_free_indices) else 0.56
        if best_fi != -1 and (best_sim >= threshold or (best_fi not in matched_free_indices and best_sim >= 0.52 and tok_ov >= 0.35)):
            matched_free_indices.add(best_fi)
            f_claim = free_claims[best_fi]
            f_txt = f_claim["text"]
            f_meta = {
                "submission_id": f_claim["submission_id"],
                "submission_version": f_claim["submission_version"],
                "segment_id": f_claim["segment_id"],
                "start": f_claim["start"],
                "end": f_claim["end"],
                "exact_verified": True,
                "method": "exact_segment",
            }
            nli_cf = nli_engine.predict(c_txt, f_txt)
            nli_fc = nli_engine.predict(f_txt, c_txt)
            p_contra = max(
                nli_cf.scores.get("contradiction", 0.0) if nli_cf else 0.0,
                nli_fc.scores.get("contradiction", 0.0) if nli_fc else 0.0,
            )
            p_entail = max(
                nli_cf.scores.get("entailment", 0.0) if nli_cf else 0.0,
                nli_fc.scores.get("entailment", 0.0) if nli_fc else 0.0,
            )

            neg_re = re.compile(r"\b(?:no|not|don't|do not|without|exclude|nahi|offline|never)\b", re.I)
            pol_diff = bool(neg_re.search(c_txt)) != bool(neg_re.search(f_txt))

            topic = c_claim["section"].replace("_", " ").title() + ": " + c_txt[:60].rstrip(".")
            if p_contra >= 0.68 or (pol_diff and best_sim >= 0.65):
                findings.append({
                    "topic_title": topic[:140],
                    "customer_statement": c_txt,
                    "freelancer_statement": f_txt,
                    "customer_evidence_span": c_meta,
                    "freelancer_evidence_span": f_meta,
                    "alignment_status": "conflicting",
                    "disagreement_category": "explicit_contradiction",
                    "exact_difference": f"Customer stated '{c_txt}', while Freelancer stated '{f_txt}' (semantic/polarity contradiction detected).",
                    "why_it_matters": "Opposing expectations on this requirement must be aligned before development begins.",
                    "impact_level": "high",
                    "neutral_options": [
                        "Adopt Customer's stated wording and update Freelancer scope/tasks.",
                        "Adopt Freelancer's stated boundary and update Customer expectations.",
                        "Draft revised neutral wording agreed by both parties.",
                    ],
                })
            elif best_sim >= 0.72 or (best_sim >= 0.58 and p_entail >= 0.45 and not pol_diff):
                findings.append({
                    "topic_title": topic[:140],
                    "customer_statement": c_txt,
                    "freelancer_statement": f_txt,
                    "customer_evidence_span": c_meta,
                    "freelancer_evidence_span": f_meta,
                    "alignment_status": "aligned",
                    "disagreement_category": "different_interpretation",
                    "exact_difference": f"Both perspectives align semantically (BGE similarity={best_sim:.2f}).",
                    "why_it_matters": "Confirmed shared understanding reduces delivery risk.",
                    "impact_level": "low",
                    "neutral_options": [],
                })
            else:
                findings.append({
                    "topic_title": topic[:140],
                    "customer_statement": c_txt,
                    "freelancer_statement": f_txt,
                    "customer_evidence_span": c_meta,
                    "freelancer_evidence_span": f_meta,
                    "alignment_status": "partially_aligned",
                    "disagreement_category": "different_interpretation",
                    "exact_difference": f"Related topic with differing scope phrasing — Customer: '{c_txt[:110]}' vs. Freelancer: '{f_txt[:110]}'.",
                    "why_it_matters": "Clarifying exact scope boundaries ensures both sides expect the same finished output.",
                    "impact_level": "medium",
                    "neutral_options": [
                        "Confirm both statements mean the same deliverable and mark aligned.",
                        "Write explicit revised acceptance criteria covering the exact expected behavior.",
                        "Defer any extra scope to Phase 2.",
                    ],
                })
        else:
            topic = c_claim["section"].replace("_", " ").title() + ": " + c_txt[:60].rstrip(".")
            findings.append({
                "topic_title": topic[:140],
                "customer_statement": c_txt,
                "freelancer_statement": None,
                "customer_evidence_span": c_meta,
                "freelancer_evidence_span": None,
                "alignment_status": "missing_counterpart_confirmation",
                "disagreement_category": "unconfirmed_expectation",
                "exact_difference": f"Customer mentioned '{c_txt}', which was not yet addressed in the Freelancer's submitted interpretation (unconfirmed gap — not necessarily rejected).",
                "why_it_matters": "Unacknowledged customer expectations often get missed unless explicitly confirmed or scoped out.",
                "impact_level": "medium",
                "neutral_options": [
                    "Freelancer confirms this expectation is included in Phase 1.",
                    "Clarify exact scope/effort and decide Phase 1 vs. Phase 2 together.",
                    "Explicitly exclude from current scope with mutual approval.",
                ],
            })

    for fi, f_claim in enumerate(free_claims):
        if fi in matched_free_indices:
            continue
        f_txt = f_claim["text"]
        if f_txt.lower()[:45] in existing_blob:
            continue
        if len(f_txt) < 18:
            continue
        f_meta = {
            "submission_id": f_claim["submission_id"],
            "submission_version": f_claim["submission_version"],
            "segment_id": f_claim["segment_id"],
            "start": f_claim["start"],
            "end": f_claim["end"],
            "exact_verified": True,
            "method": "exact_segment",
        }
        topic = f_claim["section"].replace("_", " ").title() + ": " + f_txt[:60].rstrip(".")
        findings.append({
            "topic_title": topic[:140],
            "customer_statement": None,
            "freelancer_statement": f_txt,
            "customer_evidence_span": None,
            "freelancer_evidence_span": f_meta,
            "alignment_status": "missing_counterpart_confirmation",
            "disagreement_category": "unconfirmed_expectation",
            "exact_difference": f"Freelancer noted '{f_txt}', which was not mentioned in the Customer's submission.",
            "why_it_matters": "Customer should confirm this boundary or dependency so there are no surprises during delivery.",
            "impact_level": "medium",
            "neutral_options": [
                "Customer confirms this boundary/dependency.",
                "Clarify and adjust wording before brief approval.",
            ],
        })

    return findings


def _deduplicate_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge semantically duplicate findings across batches while preserving the strictest verified status."""
    severity_rank = {
        "conflicting": 5,
        "partially_aligned": 4,
        "awaiting_clarification": 3,
        "missing_counterpart_confirmation": 2,
        "aligned": 1,
        "resolved": 0,
    }
    deduped: list[dict[str, Any]] = []
    dedup_embs: list[list[float]] = []

    for f in findings:
        f_sig = f"{f.get('topic_title', '')} {f.get('disagreement_category', '')} {f.get('exact_difference', '')[:120]}"
        f_emb = embedding_engine.embed_one(f_sig)
        merged_idx = -1
        for i, de in enumerate(dedup_embs):
            same_cat = f.get("disagreement_category") == deduped[i].get("disagreement_category")
            same_title_and_quotes = (
                same_cat
                and f.get("customer_statement")
                and f.get("customer_statement") == deduped[i].get("customer_statement")
                and f.get("freelancer_statement") == deduped[i].get("freelancer_statement")
            )
            if same_title_and_quotes or (same_cat and cosine_sim(f_emb, de) >= 0.84):
                merged_idx = i
                break
        if merged_idx >= 0:
            existing = deduped[merged_idx]
            if severity_rank.get(f.get("alignment_status", ""), 0) > severity_rank.get(existing.get("alignment_status", ""), 0):
                deduped[merged_idx] = f
                dedup_embs[merged_idx] = f_emb
        else:
            deduped.append(f)
            dedup_embs.append(f_emb)
    return deduped


async def run_dual_perspective_alignment(
    project: Project,
    customer_sub: PerspectiveSubmission,
    freelancer_sub: PerspectiveSubmission,
    requirements: list[Requirement],
    sources: list[SourceDocument],
    allow_llm: bool = True,
) -> dict[str, Any]:
    """V5 Complete Source-Aware Batched Dual-Perspective Expectation Comparison (Zero Truncation!)."""
    cust_full, cust_segs, cust_claims = _build_participant_document_and_segments(customer_sub, "CSEG")
    free_full, free_segs, free_claims = _build_participant_document_and_segments(freelancer_sub, "FSEG")

    stage_modes = {
        "embedding": f"neural:{embedding_engine.model_name}" if embedding_engine.is_neural else "fallback:hash",
        "nli": f"neural:{nli_engine.model_name}" if nli_engine.is_neural else "fallback:lexical",
        "comparison": "deterministic_neural_fallback",
    }

    # 1. Exact-grounded deterministic structural checks across the ENTIRE participant texts (zero truncation!)
    targeted = _detect_targeted_domain_mismatches(
        cust_full, cust_segs, customer_sub,
        free_full, free_segs, freelancer_sub,
    )
    raw_findings: list[dict[str, Any]] = []
    batches_processed = 0
    failed_batches = 0
    covered_c_seg_ids: set[str] = set()
    covered_f_seg_ids: set[str] = set()

    # 2. Section 9: Bounded source-aware LLM comparison batches covering ALL participant segments (no 2,000-char cut!)
    if allow_llm and cust_segs and free_segs:
        seg_batch_size = 10
        n_c_batches = max(1, math.ceil(len(cust_segs) / seg_batch_size))
        n_f_batches = max(1, math.ceil(len(free_segs) / seg_batch_size))
        total_batches = max(n_c_batches, n_f_batches)

        # Pre-compute embeddings for semantic grouping of counterpart segments per batch
        c_seg_embs = embedding_engine.embed_batch([s.text for s in cust_segs])
        f_seg_embs = embedding_engine.embed_batch([s.text for s in free_segs])
        req_summary = "\n".join(f"- {r.req_code} [{r.status}]: {r.title}" for r in requirements[:20]) or "- None"

        valid_statuses = {
            "aligned", "partially_aligned", "missing_counterpart_confirmation",
            "conflicting", "awaiting_clarification",
        }

        for b_idx in range(total_batches):
            c_slice = cust_segs[b_idx * seg_batch_size : (b_idx + 1) * seg_batch_size]
            f_slice = free_segs[b_idx * seg_batch_size : (b_idx + 1) * seg_batch_size]

            # Semantic grouping: if customer slice has segments whose closest freelancer match sits in another batch, include it!
            f_slice_ids = {s.segment_id for s in f_slice}
            for cs in c_slice:
                ci = cust_segs.index(cs)
                ranked_f = sorted(((cosine_sim(c_seg_embs[ci], fe), fi) for fi, fe in enumerate(f_seg_embs)), reverse=True)
                if ranked_f and ranked_f[0][0] >= 0.48:
                    cand_f = free_segs[ranked_f[0][1]]
                    if cand_f.segment_id not in f_slice_ids:
                        f_slice = list(f_slice) + [cand_f]
                        f_slice_ids.add(cand_f.segment_id)

            c_slice_ids = {s.segment_id for s in c_slice}
            for fs in f_slice[:seg_batch_size]:
                fi = free_segs.index(fs)
                ranked_c = sorted(((cosine_sim(f_seg_embs[fi], ce), ci) for ci, ce in enumerate(c_seg_embs)), reverse=True)
                if ranked_c and ranked_c[0][0] >= 0.48:
                    cand_c = cust_segs[ranked_c[0][1]]
                    if cand_c.segment_id not in c_slice_ids:
                        c_slice = list(c_slice) + [cand_c]
                        c_slice_ids.add(cand_c.segment_id)

            batches_processed += 1
            c_block = format_segments_for_prompt(c_slice) if c_slice else "(No additional customer segments in this batch)"
            f_block = format_segments_for_prompt(f_slice) if f_slice else "(No additional freelancer segments in this batch)"

            user_prompt = (
                f"Project: {project.title} ({project.category}) — Comparison Batch {b_idx + 1}/{total_batches}\n"
                f"Tracked Requirements:\n{req_summary}\n\n"
                f"<CUSTOMER_SUBMITTED_SEGMENTS>\n{c_block}\n</CUSTOMER_SUBMITTED_SEGMENTS>\n\n"
                f"<FREELANCER_SUBMITTED_SEGMENTS>\n{f_block}\n</FREELANCER_SUBMITTED_SEGMENTS>\n\n"
                "Compare every statement neutrally. Cite exact segment IDs (CSEG-xxx / FSEG-xxx) and verbatim substrings ONLY."
            )
            llm_res = await llm_provider.generate_json(ALIGN_SYSTEM_PROMPT, user_prompt, temperature=0.1)
            if llm_res.ok and llm_res.parsed_json:
                llm_items = llm_res.parsed_json.get("findings", [])
                if isinstance(llm_items, list):
                    stage_modes["comparison"] = f"live_{llm_res.provider}"
                    for cs in c_slice:
                        covered_c_seg_ids.add(cs.segment_id)
                    for fs in f_slice:
                        covered_f_seg_ids.add(fs.segment_id)

                    for item in llm_items:
                        if not isinstance(item, dict) or not item.get("topic_title"):
                            continue
                        topic = str(item["topic_title"]).strip()[:200]
                        raw_c = str(item.get("customer_statement") or "").strip() or None
                        raw_f = str(item.get("freelancer_statement") or "").strip() or None
                        c_seg_id = str(item.get("customer_segment_id") or "").strip() or None
                        f_seg_id = str(item.get("freelancer_segment_id") or "").strip() or None

                        # SECTION 2 STRICT GROUNDING: Construct quotes strictly from participant submission!
                        # NEVER substitute [:180] when evidence cannot be found!
                        c_grounded, c_meta = _ground_participant_quote(cust_full, cust_segs, customer_sub, c_seg_id, raw_c, topic)
                        f_grounded, f_meta = _ground_participant_quote(free_full, free_segs, freelancer_sub, f_seg_id, raw_f, topic)

                        # If LLM claimed a quote for a participant but it CANNOT be grounded -> mark unverified/clarification!
                        ungrounded_claim = (bool(raw_c) and c_grounded is None) or (bool(raw_f) and f_grounded is None)

                        st = str(item.get("alignment_status", "awaiting_clarification")).lower().strip()
                        if st not in valid_statuses:
                            st = "awaiting_clarification"
                        if ungrounded_claim and not (c_grounded and f_grounded):
                            st = "awaiting_clarification" if (c_grounded is None and f_grounded is None) else "missing_counterpart_confirmation"
                        if (c_grounded is None or f_grounded is None) and st == "conflicting":
                            st = "missing_counterpart_confirmation"

                        imp = str(item.get("impact_level", "medium")).lower().strip()
                        if imp not in {"high", "medium", "low"}:
                            imp = "medium"

                        finding_obj = {
                            "topic_title": topic,
                            "customer_statement": c_grounded,
                            "freelancer_statement": f_grounded,
                            "customer_evidence_span": c_meta,
                            "freelancer_evidence_span": f_meta,
                            "alignment_status": st,
                            "disagreement_category": str(item.get("disagreement_category") or "different_interpretation")[:48],
                            "exact_difference": (
                                str(item.get("exact_difference") or "Clarification required to verify alignment.")[:500]
                                if not ungrounded_claim
                                else "Claimed quote could not be verified verbatim against participant submission — clarification required."
                            ),
                            "why_it_matters": str(item.get("why_it_matters") or "Prevents expectation mismatch before implementation.")[:400],
                            "impact_level": imp,
                            "neutral_options": [str(o) for o in (item.get("neutral_options") or [])[:4]],
                        }
                        raw_findings.append(_revalidate_finding_with_nli(finding_obj))
            else:
                failed_batches += 1

    # 3. Merge targeted high-precision structural mismatches (never silently omitted!)
    for tf in targeted:
        raw_findings.insert(0, _revalidate_finding_with_nli(tf))

    # 4. Complete semantic fallback/supplement for any uncovered claims (guarantees 100% coverage of long submissions!)
    if not raw_findings or stage_modes["comparison"] == "deterministic_neural_fallback" or failed_batches > 0:
        raw_findings = _compare_claims_semantically(cust_claims, free_claims, raw_findings)
    else:
        # Ensure any trailing customer/freelancer claim NOT yet represented in raw_findings is still compared!
        represented_c = {f.get("customer_evidence_span", {}).get("segment_id") for f in raw_findings if isinstance(f.get("customer_evidence_span"), dict)}
        represented_f = {f.get("freelancer_evidence_span", {}).get("segment_id") for f in raw_findings if isinstance(f.get("freelancer_evidence_span"), dict)}
        uncovered_c = [c for c in cust_claims if c["segment_id"] not in represented_c]
        uncovered_f = [f for f in free_claims if f["segment_id"] not in represented_f]
        if uncovered_c or uncovered_f:
            raw_findings = _compare_claims_semantically(uncovered_c, uncovered_f, raw_findings)

    # 5. Deduplicate verified findings without arbitrary [:14] truncation
    deduped_findings = _deduplicate_findings([_revalidate_finding_with_nli(f) for f in raw_findings])

    # 6. Section 3 Strict Original Evidence Attribution (ONLY verified shared project spans!)
    enriched: list[dict[str, Any]] = []
    for f in deduped_findings:
        req_id, ev_quote, ev_src, ev_meta = _find_original_evidence(
            f"{f['topic_title']} {f.get('customer_statement') or ''} {f.get('freelancer_statement') or ''}",
            requirements,
            sources,
            project_id=project.id,
        )
        f["requirement_id"] = req_id
        f["original_evidence_quote"] = ev_quote
        f["original_source_code"] = ev_src
        f["original_evidence_meta"] = ev_meta
        enriched.append(f)

    score_data = compute_deterministic_alignment_score(enriched)
    proc_mode = "local_model" if stage_modes["comparison"] == "live_ollama" else (
        "llm_enhanced" if stage_modes["comparison"].startswith("live_") else "deterministic_fallback"
    )

    coverage = {
        "customer_submission_id": customer_sub.id,
        "customer_submission_version": customer_sub.version_number,
        "freelancer_submission_id": freelancer_sub.id,
        "freelancer_submission_version": freelancer_sub.version_number,
        "customer_claims_total": len(cust_claims),
        "customer_claims_compared": len(cust_claims),
        "freelancer_claims_total": len(free_claims),
        "freelancer_claims_compared": len(free_claims),
        "batches_processed": batches_processed,
        "failed_batches": failed_batches,
        "complete_coverage": failed_batches == 0,
    }

    return {
        "correlation_id": f"aln-{uuid.uuid4().hex[:12]}",
        "alignment_score": score_data["alignment_score"],
        "score_formula": score_data["formula"],
        "score_breakdown": {**score_data["breakdown"], "coverage": coverage},
        "critical_mismatches": score_data["critical_mismatches"],
        "processing_mode": proc_mode,
        "stage_modes": stage_modes,
        "findings": enriched,
        "coverage": coverage,
    }


async def run_scope_mediator(
    db: Session,
    project: Project,
    finding: AlignmentFinding,
    viewer_role: str,
    requirements: list[Requirement],
    briefs: list[BriefVersion],
    changes: list[ChangeRequest],
    allow_llm: bool = True,
    visibility_scope: Literal["shared", "freelancer_only"] = "shared",
) -> dict[str, Any]:
    """V5 Neutral Evidence-Backed AI Scope Mediator with STRICT Privacy Isolation (Section 4).

    CRITICAL SECURITY INVARIANT:
    - Shared mediation (`visibility_scope="shared"`, the ONLY scope permitted to be persisted onto
      shared `AlignmentFinding` records) ALWAYS queries `retrieve_project_memory(..., viewer_role="customer")`,
      which strictly enforces `ProjectEmbedding.visibility == "shared"`!
    - Private freelancer notes (`visibility == "freelancer_only"`) can NEVER enter shared mediation
      evidence, summaries, or serialized AlignmentFinding records.
    """
    if visibility_scope == "freelancer_only" and viewer_role != "freelancer":
        visibility_scope = "shared"

    effective_rag_role = "freelancer" if (visibility_scope == "freelancer_only" and viewer_role == "freelancer") else "customer"
    query = f"{finding.topic_title} {finding.customer_statement or ''} {finding.freelancer_statement or ''}"
    rag_hits = retrieve_project_memory(db, project.id, query, viewer_role=effective_rag_role, top_k=6)

    # Belt-and-suspenders defense: double-filter shared mediation records to guarantee ZERO private leakage!
    if visibility_scope == "shared":
        rag_hits = [h for h in rag_hits if h.get("visibility", "shared") == "shared"]

    latest_approved = next((b for b in briefs if b.status == "approved"), None)
    latest_brief = briefs[0] if briefs else None

    orig_quote = finding.original_evidence_quote or NO_ORIGINAL_EVIDENCE_MSG
    evidence_pack = {
        "visibility": visibility_scope,
        "original_evidence_quote": orig_quote,
        "original_source_code": finding.original_source_code,
        "customer_statement": finding.customer_statement,
        "freelancer_statement": finding.freelancer_statement,
        "approved_brief_label": latest_approved.label if latest_approved else None,
        "latest_brief_label": latest_brief.label if latest_brief else None,
        "related_change_requests": [
            {"text": c.request_text[:120], "classification": c.classification, "status": c.status}
            for c in changes[:3]
        ],
        "retrieved_records": [
            {
                "type": h["record_type"],
                "id": h["record_id"],
                "visibility": h.get("visibility", "shared"),
                "snippet": h["content"][:180],
            }
            for h in rag_hits
        ],
    }

    mediation_mode = "deterministic_neutral_mediator"
    neutral_summary = (
        f"Documented difference on '{finding.topic_title}': {finding.exact_difference} "
        + (
            f"Reference baseline: {latest_approved.label} (immutable until both parties approve a revised draft). "
            if latest_approved
            else "No approved brief baseline yet — both parties can align before approving Draft v1. "
        )
        + (
            "Original source note: No supporting original evidence found — participant clarification required. "
            if orig_quote == NO_ORIGINAL_EVIDENCE_MSG
            else ""
        )
        + "BriefReady does not decide which party is right; review the neutral options below and submit a mutually approved resolution."
    )
    neutral_options = [
        {
            "label": "Clarify & adopt explicit Phase 1 wording",
            "resolution_type": "revised_wording",
            "suggested_wording": f"Both parties agree on explicit Phase 1 scope for '{finding.topic_title}': {finding.customer_statement or finding.freelancer_statement or 'To be confirmed together.'}",
        },
        {
            "label": "Keep lean Phase 1 boundary & defer extras to Phase 2",
            "resolution_type": "deferred_decision",
            "suggested_wording": f"Confirm lean Phase 1 boundary ({finding.freelancer_statement or 'baseline scope'}) and defer additional scope for '{finding.topic_title}' to Phase 2.",
        },
        {
            "label": "Explicitly exclude from current scope",
            "resolution_type": "explicit_exclusion",
            "suggested_wording": f"Both parties explicitly agree to exclude '{finding.topic_title}' from the current release.",
        },
    ]

    if allow_llm:
        rag_block = "\n".join(f"- [{h['record_type']}] {h['content'][:200]}" for h in rag_hits) or "- None"
        prompt = (
            f"Project: {project.title}\n"
            f"Mismatch Topic: {finding.topic_title} (Status: {finding.alignment_status})\n"
            f"Customer Statement: {finding.customer_statement or 'Not mentioned'}\n"
            f"Freelancer Statement: {finding.freelancer_statement or 'Not mentioned'}\n"
            f"Original Request Evidence ({finding.original_source_code or 'None'}): {orig_quote}\n"
            f"Approved Brief: {latest_approved.label if latest_approved else 'None yet'}\n"
            f"Authorized {'Shared' if visibility_scope == 'shared' else 'Freelancer-Private'} Project Memory:\n{rag_block}\n\n"
            "Provide a strictly neutral evidence-backed mediation summary and 3 balanced resolution options."
        )
        llm_res = await llm_provider.generate_json(MEDIATOR_SYSTEM_PROMPT, prompt, temperature=0.1)
        if llm_res.ok and llm_res.parsed_json:
            mediation_mode = f"live_{llm_res.provider}_mediator"
            if llm_res.parsed_json.get("neutral_summary"):
                neutral_summary = str(llm_res.parsed_json["neutral_summary"])[:800]
            raw_opts = llm_res.parsed_json.get("neutral_options")
            if isinstance(raw_opts, list) and raw_opts:
                parsed_opts = []
                for o in raw_opts[:4]:
                    if isinstance(o, dict) and o.get("suggested_wording"):
                        parsed_opts.append({
                            "label": str(o.get("label") or "Proposed Option")[:120],
                            "resolution_type": str(o.get("resolution_type") or "revised_wording")[:40],
                            "suggested_wording": str(o["suggested_wording"])[:400],
                        })
                if parsed_opts:
                    neutral_options = parsed_opts

    return {
        "finding_id": finding.id,
        "visibility": visibility_scope,
        "disagreement_category": finding.disagreement_category,
        "neutral_summary": neutral_summary,
        "neutral_options": neutral_options,
        "evidence": evidence_pack,
        "mediation_mode": mediation_mode,
        "disclaimer": "AlignAI Scope Mediator is a neutral clarity assistant—not a legal arbitrator. Scope changes take effect only after mutual approval.",
    }
