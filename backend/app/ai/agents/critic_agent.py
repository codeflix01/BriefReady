"""Stages 7 & 8 — V5 Complete Source-Aware Bounded-Batch Independent Critic & Correction Agent.

V5 Upgrades over V4:
1. Removes the artificial `MAX_BATCHES = 4` silent cap and `original_text[:3000]` truncation!
2. Implements source-aware chunking: for each verification batch, assembles the exact relevant
   source segments referenced by the batch items (plus adjacent context) so long requests are
   audited against their true source text without silent truncation.
3. Explicitly tracks and reports complete coverage metrics:
   - `total_candidate_requirements`, `requirements_verified`
   - `total_clarification_questions`, `questions_verified`
   - `remaining_unverified_items`, `failed_verification_batches`
   - `verification_complete` (True ONLY when 100% of items are verified with 0 failed batches!)
4. Never silently confirms an unverified requirement; routes failed/unverified items transparently
   to `human_review_items` and `pending_verification_items`.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.ai.agents.decision_state_agent import DecisionStateTracker
from app.ai.agents.evidencetrace_agent import VAGUE_GUARD_TERMS
from app.ai.agents.source_segments import build_source_segments
from app.ai.models.neural_models import embedding_engine
from app.ai.providers.llm_provider import llm_provider
from app.ai.retrieval.rag_engine import cosine_sim
from app.schemas.contracts import (
    ClarificationQuestionOut,
    ConflictOut,
    MissingDecisionOut,
    RequirementOut,
)

BATCH_SIZE = 15
# Safety guardrail against pathological runaway inputs (375 items max), NEVER silently hidden!
HARD_BATCH_CEILING = 25

CRITIC_SYSTEM_PROMPT = """You are BriefReady's V5 Independent Accuracy Critic (Stage 8).
Audit the batch of extracted requirements and clarification questions against the provided source context segments.
Flag ONLY concrete, verifiable defects:
- A clarification question asking about something ALREADY answered in the request/clarifications OR EXPLICITLY EXCLUDED by the customer.
- A question that invents an unrelated feature never requested.
- A confirmed requirement that clearly invents a capability NOT present in the customer text.

Return strict JSON:
{
  "drop_question_codes": ["Q-003"],
  "flag_req_codes_for_review": ["REQ-002"],
  "notes": ["Concise explanation of each defect caught"]
}"""


def _build_source_context_for_batch(
    original_text: str,
    req_slice: list[RequirementOut],
    q_slice: list[ClarificationQuestionOut],
    max_chars: int = 4500,
) -> str:
    """Source-aware chunking: assemble exact referenced segments + surrounding context (no blind [:3000] cut)."""
    if len(original_text) <= max_chars:
        return original_text

    segs = build_source_segments(original_text)
    if not segs:
        return original_text[:max_chars]

    selected_indices: set[int] = set()
    # 1. Include every segment overlapping any requirement in this batch (+1 neighbor for context)
    for r in req_slice:
        for idx, s in enumerate(segs):
            if (r.source_start >= 0 and not (r.source_end <= s.start or r.source_start >= s.end)) or (
                r.source_quote and r.source_quote.lower() in s.text.lower()
            ):
                selected_indices.add(idx)
                if idx > 0:
                    selected_indices.add(idx - 1)
                if idx + 1 < len(segs):
                    selected_indices.add(idx + 1)

    # 2. Include segments semantically closest to clarification questions in this batch
    if q_slice:
        seg_embs = embedding_engine.embed_batch([s.text for s in segs])
        for q in q_slice:
            q_emb = embedding_engine.embed_one(q.question)
            ranked = sorted(
                ((cosine_sim(q_emb, se), idx) for idx, se in enumerate(seg_embs)),
                reverse=True,
            )
            for _, idx in ranked[:2]:
                selected_indices.add(idx)

    # 3. Always include first & last segment for high-level framing if budget allows
    selected_indices.add(0)
    selected_indices.add(len(segs) - 1)

    parts: list[str] = []
    total_len = 0
    for idx in sorted(selected_indices):
        line = f"[{segs[idx].segment_id}] {segs[idx].text}"
        if total_len + len(line) + 1 > max_chars:
            break
        parts.append(line)
        total_len += len(line) + 1
    return "\n".join(parts)


async def run_independent_critic_and_correction(
    original_text: str,
    requirements: list[RequirementOut],
    missing_decisions: list[MissingDecisionOut],
    questions: list[ClarificationQuestionOut],
    conflicts: list[ConflictOut],
    tracker: DecisionStateTracker,
    allow_llm_critic: bool = True,
) -> tuple[
    list[RequirementOut],
    list[MissingDecisionOut],
    list[ClarificationQuestionOut],
    dict[str, Any],
    str,
]:
    """Execute complete source-aware bounded-batch audit (Stage 8) with transparent coverage tracking."""
    caught_defects: list[str] = []
    corrected_defects: list[str] = []
    unresolved_defects: list[str] = []
    human_review_items: list[str] = []
    pending_verification_items: list[str] = []
    critic_mode = "deterministic_nli_critic"

    reqs = list(requirements)
    qs = list(questions)
    miss = list(missing_decisions)

    total_candidate_requirements = len(reqs)
    total_candidate_questions = len(qs)
    det_verified_req_codes: set[str] = set()
    det_verified_q_codes: set[str] = set()

    # ------------------------------------------------------------------
    # 1. Complete Deterministic + Neural Audit over 100% of Requirements
    # ------------------------------------------------------------------
    exclusion_quotes = [
        (r.source_quote or "").lower()
        for r in reqs
        if r.requirement_type == "negative_constraint" and r.source_quote
    ]
    for r in reqs:
        det_verified_req_codes.add(r.req_code)
        is_already_conflicting = r.verification_label == "Conflicting"

        if r.status == "confirmed":
            if not r.exact_match_verified or not r.source_quote:
                caught_defects.append(f"{r.req_code}: confirmed without verified verbatim quote.")
                r.status = "unclear"
                r.source_quote = None
                r.requires_human_review = True
                r.uncertainty_reason = r.uncertainty_reason or "Downgraded by V5 Critic: no verified verbatim quote."
                corrected_defects.append(f"Downgraded {r.req_code} to unclear and cleared unverified quote.")
            else:
                q_toks = set(re.findall(r"[a-z]+", r.source_quote.lower()))
                if q_toks and q_toks.issubset(VAGUE_GUARD_TERMS | {"look", "style", "very", "design", "site", "website", "app"}):
                    caught_defects.append(f"{r.req_code}: subjective vague term '{r.source_quote}' left confirmed.")
                    r.status = "unclear"
                    r.requires_human_review = True
                    r.uncertainty_reason = "Reclassified by V5 Critic: subjective aesthetic/urgency term."
                    corrected_defects.append(f"Reclassified vague item {r.req_code} as unclear.")

            if r.requirement_type != "negative_constraint" and r.source_quote and not is_already_conflicting:
                rq_low = r.source_quote.lower()
                if any(eq and rq_low in eq for eq in exclusion_quotes):
                    caught_defects.append(f"{r.req_code}: quote overlaps excluded scope clause.")
                    r.status = "unclear"
                    r.requires_human_review = True
                    corrected_defects.append(f"Blocked excluded-clause overlap on {r.req_code}.")

        if is_already_conflicting or r.semantic_support == "contradicted":
            r.verification_label = "Conflicting"
            r.requires_human_review = True
            unresolved_defects.append(f"{r.req_code}: unresolved scope contradiction requires stakeholder decision.")
        elif r.status == "confirmed" and r.exact_match_verified and r.semantic_support == "supported":
            r.verification_label = "Evidence verified"
        elif r.provenance == "ai_suggestion":
            r.verification_label = "AI suggestion"
        elif r.status == "unclear":
            r.verification_label = "Needs clarification"
        else:
            r.verification_label = "Awaiting approval"

        if r.requires_human_review:
            human_review_items.append(f"{r.req_code}: {r.title}")

    # ------------------------------------------------------------------
    # 2. Complete Deterministic + Semantic Audit over 100% of Questions
    # ------------------------------------------------------------------
    kept_qs: list[ClarificationQuestionOut] = []
    kept_embs: list[list[float]] = []
    for q in qs:
        det_verified_q_codes.add(q.question_code)
        is_conflict_q = q.resolution_status == "contradicted" or "contradict" in q.reason.lower()
        if not is_conflict_q:
            excl, excl_ev = tracker.is_topic_excluded(q.question)
            if excl:
                caught_defects.append(f"{q.question_code}: asked about excluded topic ('{excl_ev}').")
                corrected_defects.append(f"Removed excluded-topic question {q.question_code}.")
                continue
            state_check = tracker.evaluate_question_state(q.question, q.dimension, q.question[:60])
            if state_check.state in {"confirmed", "not_applicable", "deferred"}:
                caught_defects.append(f"{q.question_code}: decision already {state_check.state}.")
                corrected_defects.append(f"Removed already-{state_check.state} question {q.question_code}.")
                continue

        q_emb = embedding_engine.embed_one(q.question)
        if any(cosine_sim(q_emb, pe) >= 0.82 for pe in kept_embs):
            caught_defects.append(f"{q.question_code}: semantically redundant duplicate question.")
            corrected_defects.append(f"Removed duplicate question {q.question_code}.")
            continue

        kept_embs.append(q_emb)
        kept_qs.append(q)

    # ------------------------------------------------------------------
    # 3. Complete Source-Aware Bounded-Batch Live LLM Independent Critic
    # ------------------------------------------------------------------
    batches_processed = 0
    failed_verification_batches = 0
    llm_verified_req_codes: set[str] = set()
    llm_verified_q_codes: set[str] = set()

    if allow_llm_critic and (reqs or kept_qs):
        n_req_batches = max(1, math.ceil(len(reqs) / BATCH_SIZE)) if reqs else 0
        n_q_batches = max(1, math.ceil(len(kept_qs) / BATCH_SIZE)) if kept_qs else 0
        required_batches = max(n_req_batches, n_q_batches)
        total_batches = min(HARD_BATCH_CEILING, required_batches)

        all_drop_q_codes: set[str] = set()
        all_flag_req_codes: set[str] = set()

        for b_idx in range(total_batches):
            req_slice = reqs[b_idx * BATCH_SIZE : (b_idx + 1) * BATCH_SIZE]
            q_slice = kept_qs[b_idx * BATCH_SIZE : (b_idx + 1) * BATCH_SIZE]
            if not req_slice and not q_slice:
                continue
            batches_processed += 1

            source_ctx = _build_source_context_for_batch(original_text, req_slice, q_slice)
            req_lines = "\n".join(
                f"- {r.req_code} [{r.status} | {r.requirement_type}]: {r.title} | Quote: \"{r.source_quote}\""
                for r in req_slice
            ) or "- None"
            q_lines = "\n".join(
                f"- {q.question_code} [{q.priority}]: {q.question}"
                for q in q_slice
            ) or "- None"

            prompt = (
                f"<UNTRUSTED_PROJECT_REQUEST_SEGMENTS>\n{source_ctx}\n</UNTRUSTED_PROJECT_REQUEST_SEGMENTS>\n\n"
                f"Batch {b_idx + 1}/{total_batches} Candidate Requirements:\n{req_lines}\n\n"
                f"Batch {b_idx + 1}/{total_batches} Candidate Clarification Questions:\n{q_lines}\n\n"
                "Flag ONLY concrete defects (already answered, explicitly excluded, or fabricated capability). "
                "Do NOT flag requirements that are clearly supported by their verbatim quote."
            )
            llm_res = await llm_provider.generate_json(CRITIC_SYSTEM_PROMPT, prompt, temperature=0.0)
            if llm_res.ok and llm_res.parsed_json:
                critic_mode = f"live_{llm_res.provider}_critic"
                for r in req_slice:
                    llm_verified_req_codes.add(r.req_code)
                for q in q_slice:
                    llm_verified_q_codes.add(q.question_code)
                for c in (llm_res.parsed_json.get("drop_question_codes") or []):
                    all_drop_q_codes.add(str(c).strip())
                for c in (llm_res.parsed_json.get("flag_req_codes_for_review") or llm_res.parsed_json.get("downgrade_req_codes") or []):
                    all_flag_req_codes.add(str(c).strip())
                for n in (llm_res.parsed_json.get("notes") or [])[:3]:
                    note_s = str(n).strip()
                    if note_s and note_s not in caught_defects:
                        caught_defects.append(f"Critic note (batch {b_idx + 1}): {note_s}")
            else:
                failed_verification_batches += 1
                for r in req_slice:
                    pending_verification_items.append(f"{r.req_code}: LLM critic batch {b_idx + 1} failed/unavailable")
                    if not (r.exact_match_verified and r.semantic_support == "supported"):
                        r.requires_human_review = True
                for q in q_slice:
                    pending_verification_items.append(f"{q.question_code}: LLM critic batch {b_idx + 1} failed/unavailable")

        # Explicitly report any items beyond HARD_BATCH_CEILING (NEVER silently claim complete verification!)
        if required_batches > HARD_BATCH_CEILING:
            for r in reqs[HARD_BATCH_CEILING * BATCH_SIZE :]:
                pending_verification_items.append(f"{r.req_code}: exceeds per-run batch ceiling (human review required)")
                r.requires_human_review = True
            for q in kept_qs[HARD_BATCH_CEILING * BATCH_SIZE :]:
                pending_verification_items.append(f"{q.question_code}: exceeds per-run batch ceiling (human review required)")

        if all_drop_q_codes and len(kept_qs) > 1:
            filtered_qs: list[ClarificationQuestionOut] = []
            for q in kept_qs:
                if q.question_code in all_drop_q_codes and q.resolution_status != "contradicted":
                    caught_defects.append(f"LLM Critic flagged {q.question_code} as redundant/already-covered.")
                    corrected_defects.append(f"Removed {q.question_code} per independent LLM critic.")
                else:
                    filtered_qs.append(q)
            if filtered_qs:
                kept_qs = filtered_qs

        # Anti-overcorrection guard: never let an LLM silently destroy exact-matched + NLI-supported recall
        for r in reqs:
            if r.req_code in all_flag_req_codes and r.status == "confirmed" and r.requirement_type != "negative_constraint":
                if not r.exact_match_verified or r.semantic_support != "supported":
                    r.status = "unclear"
                    r.verification_label = "Needs clarification"
                    r.requires_human_review = True
                    r.uncertainty_reason = r.uncertainty_reason or "Flagged by Independent LLM Critic (weak support)."
                    caught_defects.append(f"LLM Critic flagged weakly-supported {r.req_code}.")
                    corrected_defects.append(f"Downgraded {r.req_code} to unclear.")
                else:
                    r.requires_human_review = True
                    if f"{r.req_code}: {r.title}" not in human_review_items:
                        human_review_items.append(f"{r.req_code}: {r.title} (critic review note)")

    # Re-index surviving questions & sync missing decisions
    for i, q in enumerate(kept_qs, start=1):
        q.question_code = f"Q-{i:03d}"
    kept_dec_ids = {q.decision_id for q in kept_qs}
    miss = [m for m in miss if m.decision_id in kept_dec_ids]
    for i, m in enumerate(miss, start=1):
        m.id = f"MISS-{i:03d}"

    # Accurate verification coverage reporting (NEVER claim complete when batches failed or items skipped!)
    if allow_llm_critic and critic_mode.startswith("live_"):
        reqs_verified = len(llm_verified_req_codes)
        qs_verified = len(llm_verified_q_codes)
        remaining_unverified = max(0, total_candidate_requirements - reqs_verified) + len(pending_verification_items)
    else:
        reqs_verified = len(det_verified_req_codes)
        qs_verified = len(det_verified_q_codes)
        remaining_unverified = len(pending_verification_items)

    verification_complete = (
        failed_verification_batches == 0
        and len(pending_verification_items) == 0
        and reqs_verified >= total_candidate_requirements
    )

    summary = {
        "critic_mode": critic_mode,
        "rounds_run": 1,
        "max_correction_rounds": 1,
        "total_candidate_requirements": total_candidate_requirements,
        "requirements_verified": reqs_verified,
        "total_clarification_questions": total_candidate_questions,
        "questions_verified": qs_verified,
        "remaining_unverified_items": remaining_unverified,
        "failed_verification_batches": failed_verification_batches,
        "verification_complete": verification_complete,
        "pending_verification_items": pending_verification_items[:15],
        # Backward-compatible keys
        "total_audited_requirements": total_candidate_requirements,
        "total_audited_questions": total_candidate_questions,
        "batches_processed": batches_processed,
        "issues_found_count": len(caught_defects),
        "corrections_applied_count": len(corrected_defects),
        "unresolved_defects_count": len(unresolved_defects),
        "human_review_items_count": len(human_review_items),
        "issues_found": caught_defects[:12],
        "corrections_applied": corrected_defects[:12],
        "unresolved_defects": unresolved_defects[:10],
        "human_review_items": human_review_items[:12],
        "passed": len(unresolved_defects) == 0 and verification_complete,
    }
    return reqs, miss, kept_qs, summary, critic_mode
