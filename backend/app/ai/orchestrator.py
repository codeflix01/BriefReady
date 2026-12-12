"""Master Agentic AI Orchestrator — V3 9-Stage Accuracy & Dynamic Intelligence Graph.

Executes a bounded state graph across 9 explicit stages:
  Stage 1: Input Validation & Prompt Injection Defense
  Stage 2: NLP, Multilingual & Hybrid Domain Profile Analysis
  Stage 3: Hybrid RAG Retrieval (Layer 1 Domain Reference + Layer 2 Authorized Project Memory)
  Stage 4: Dynamic Requirement Extraction + Dynamic Priority Engine
  Stage 5: EvidenceTrace Verification (Exact Quote + Character Offset + Pretrained DeBERTa-v3 NLI)
  Stage 6: Semantic & Neural NLI Conflict Detection (including calendar dates & answer contradictions)
  Stage 7: Dynamic Context-Aware Clarification Engine + Semantic Decision-State Filter
  Stage 8: Independent Critic / Audit & Bounded 1-Round Correction (max_correction_rounds = 1)
  Stage 9: Context-Aware Readiness Scoring & Confirmed-Only Brief Generation

Records granular per-stage processing modes (`stage_modes`), never pretends fallback output is
live LLM output, never enters infinite loops, and never grants LLMs direct database write access.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.ai.agents.brief_agent import generate_project_brief
from app.ai.agents.clarity_agent import identify_missing_and_questions
from app.ai.agents.conflict_agent import detect_conflicts
from app.ai.agents.critic_agent import run_independent_critic_and_correction
from app.ai.agents.decision_state_agent import DecisionStateTracker
from app.ai.agents.evidencetrace_agent import verify_requirements
from app.ai.agents.extraction_agent import extract_requirements
from app.ai.agents.nlp_category_agent import NLPAnalysis, analyze_nlp, load_knowledge_base
from app.ai.agents.readiness_agent import compute_readiness
from app.ai.agents.source_segments import build_source_segments
from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.retrieval.rag_engine import retrieve_domain_knowledge, retrieve_project_memory
from app.schemas.contracts import (
    AnalysisMetadataOut,
    AnalysisResultOut,
    ClarificationItemInput,
    ClarificationQuestionOut,
    ConflictOut,
    GeneratedBriefOut,
    MissingDecisionOut,
    ReadinessOut,
    RequirementOut,
    StageLogOut,
)
from app.security.auth import detect_prompt_injection


class GraphState(str, Enum):
    RECEIVED = "RECEIVED"
    VALIDATED = "VALIDATED"
    NLP_ANALYZED = "NLP_ANALYZED"
    RAG_RETRIEVED = "RAG_RETRIEVED"
    EXTRACTED = "EXTRACTED"
    VERIFIED = "VERIFIED"
    CONFLICTS_CHECKED = "CONFLICTS_CHECKED"
    CLARITY_GENERATED = "CLARITY_GENERATED"
    CRITIC_AUDITED = "CRITIC_AUDITED"
    READINESS_SCORED = "READINESS_SCORED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass
class OrchestratorContext:
    correlation_id: str
    original_request: str
    effective_text: str
    explicit_category: Optional[str] = None
    project_title: Optional[str] = None
    project_id: Optional[str] = None
    viewer_role: str = "freelancer"
    source_code: str = "SRC-001"
    allow_llm: bool = True
    previous_readiness_score: Optional[float] = None
    clarifications: list[ClarificationItemInput] = field(default_factory=list)

    state: GraphState = GraphState.RECEIVED
    steps_executed: int = 0
    max_steps: int = 16
    prompt_injection_warnings: list[str] = field(default_factory=list)
    nlp: Optional[NLPAnalysis] = None
    project_category: str = "custom_projects"
    category_confidence: float = 0.0
    domain_context: list[dict[str, Any]] = field(default_factory=list)
    project_context: list[dict[str, Any]] = field(default_factory=list)
    candidate_requirements: list[RequirementOut] = field(default_factory=list)
    verified_requirements: list[RequirementOut] = field(default_factory=list)
    verification_stats: dict[str, Any] = field(default_factory=dict)
    conflicts: list[ConflictOut] = field(default_factory=list)
    missing_decisions: list[MissingDecisionOut] = field(default_factory=list)
    clarification_questions: list[ClarificationQuestionOut] = field(default_factory=list)
    decision_tracker: Optional[DecisionStateTracker] = None
    critic_summary: dict[str, Any] = field(default_factory=dict)
    readiness: Optional[ReadinessOut] = None
    brief: Optional[GeneratedBriefOut] = None
    provider_used: str = "deterministic_nlp_rag_fallback"
    model_used: str = "briefready-v3-hybrid"
    used_fallback: bool = True
    fallback_notice: Optional[str] = None
    stage_modes: dict[str, str] = field(default_factory=dict)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    stage_logs: list[StageLogOut] = field(default_factory=list)


_VAGUE_PARAM_RE = re.compile(
    r"\b(?:asap|soon|quickly|urgent|jaldi|fast|tbd|maybe|possibly|probably|might|tentative|roughly|flexible|not\s+sure|unsure|haven't\s+decided|decide\s+later|affordable|reasonable|depending)\b",
    re.IGNORECASE,
)


def _sync_clarification_commitments(
    candidates: list[RequirementOut],
    clarifications: list[ClarificationItemInput],
    effective_text: str,
    source_code: str,
) -> list[RequirementOut]:
    """Ensure concrete clarification answers (deadline, budget, revisions, responsibilities, acceptance)
    are faithfully reflected as grounded requirements so Brief fields update dynamically without
    promoting vague or deferred answers."""
    if not clarifications:
        return candidates

    out = list(candidates)
    next_idx = len(out) + 1
    existing_quotes = {(r.source_quote or "").strip().lower() for r in out}

    for item in clarifications:
        if item.answer_type in {"skipped", "decide_later", "not_sure", "not_applicable"}:
            continue
        ans = (item.answer or "").strip()
        if not ans or len(ans) < 2:
            continue
        q_low = (item.question or "").lower()
        ans_low = ans.lower()
        is_vague = bool(_VAGUE_PARAM_RE.search(ans_low)) or ans_low in {"yes", "no", "ok", "okay"}

        cat: Optional[str] = None
        rtype: str = "functional"
        title_prefix: str = "Clarified decision"
        if re.search(r"\b(?:deadline|timeline|launch|deliver(?:y|ed)?|due\s*date|turnaround|schedule|when)\b", q_low) or re.search(r"\b(?:deadline|due\s*date|launch\s*date|delivery\s*date|target\s+timeline)\b", ans_low):
            cat, rtype, title_prefix = "timeline", "timeline", "Target timeline"
        elif re.search(r"\b(?:budget|cost|price|pricing|fee|spend|rate)\b", q_low) or re.search(r"(?:\$|USD|EUR|INR|Rs\.?|₹|£|\bbudget\b)", ans_low, re.I):
            cat, rtype, title_prefix = "budget", "budget", "Stated budget"
        elif re.search(r"\b(?:revision|revisions|feedback\s+rounds|edit\s+rounds)\b", f"{q_low} {ans_low}"):
            cat, rtype, title_prefix = "constraints", "constraint", "Revision policy"
        elif re.search(r"\b(?:responsib|who\s+will|provide|supply|assets|hosting|copy|content|photos|domain)\b", q_low):
            cat, rtype, title_prefix = "responsibilities", "responsibility", "Responsibility"
        elif re.search(r"\b(?:acceptance|sign[- ]off|approval|uat|criteria|done|verified)\b", f"{q_low} {ans_low}"):
            cat, rtype, title_prefix = "acceptance", "non_functional", "Acceptance criteria"

        if not cat:
            continue

        idx = effective_text.find(ans)
        if idx == -1:
            idx = effective_text.lower().find(ans_low)
        if idx == -1:
            continue
        verbatim_quote = effective_text[idx : idx + len(ans)]

        if verbatim_quote.lower() in existing_quotes:
            for existing in out:
                if (existing.source_quote or "").strip().lower() == verbatim_quote.lower():
                    if not is_vague and existing.status == "confirmed":
                        existing.category = cat
                        existing.requirement_type = rtype
            continue

        if ans_low in {"yes", "no"} and len(ans_low) <= 3:
            continue

        req_status = "unclear" if is_vague else "confirmed"
        out.append(
            RequirementOut(
                id=f"REQ-{next_idx:03d}",
                req_code=f"REQ-{next_idx:03d}",
                title=f"{'Unconfirmed ' + cat if is_vague else title_prefix}: {verbatim_quote[:72]}",
                description=f"Clarification answer to '{item.question[:120]}': '{verbatim_quote}'.",
                category=cat,
                requirement_type=rtype,
                status=req_status,  # type: ignore[arg-type]
                priority="high",
                priority_source="pending" if is_vague else "customer_confirmed",
                priority_score=80,
                priority_justification="Explicitly stated in project clarification response.",
                verification_label="Needs clarification" if is_vague else "Pending verification",
                source_id=source_code,
                source_quote=verbatim_quote,
                source_start=idx,
                source_end=idx + len(verbatim_quote),
                page_number=1,
                exact_match_verified=True,
                semantic_support="unverified",
                uncertainty_reason="Clarification answer remains vague/tentative and cannot be treated as confirmed." if is_vague else None,
                requires_human_review=is_vague,
                provenance="customer_stated",
            )
        )
        existing_quotes.add(verbatim_quote.lower())
        next_idx += 1

    return out


class BriefReadyOrchestrator:
    """Bounded 9-stage state graph executing BriefReady V3 dynamic intelligence."""

    async def run_analysis(
        self,
        request_text: str,
        explicit_category: Optional[str] = None,
        project_title: Optional[str] = None,
        clarifications: Optional[list[ClarificationItemInput]] = None,
        db: Optional[Session] = None,
        project_id: Optional[str] = None,
        viewer_role: str = "freelancer",
        source_code: str = "SRC-001",
        allow_llm: bool = True,
        previous_readiness_score: Optional[float] = None,
    ) -> AnalysisResultOut:
        t_total = time.perf_counter()
        clar_list = clarifications or []

        answered_lines: list[str] = []
        na_dims: set[str] = set()
        what_changed: list[str] = []
        for item in clar_list:
            if item.answer_type == "not_applicable":
                what_changed.append(f"Marked not applicable: '{item.question[:70]}'")
                continue
            if item.answer_type in {"skipped", "decide_later", "not_sure"}:
                what_changed.append(f"Deferred/uncertain ({item.answer_type}): '{item.question[:70]}'")
                continue
            if item.answer.strip():
                answered_lines.append(f"Clarification ({item.question}): {item.answer.strip()}")
                what_changed.append(f"Resolved '{item.question[:65]}' -> '{item.answer.strip()[:80]}'")

        effective_text = request_text
        if answered_lines:
            effective_text = request_text + "\n\nClarification Answers:\n" + "\n".join(answered_lines)

        ctx = OrchestratorContext(
            correlation_id=f"br-{uuid.uuid4().hex[:12]}",
            original_request=request_text,
            effective_text=effective_text,
            explicit_category=explicit_category,
            project_title=project_title,
            project_id=project_id,
            viewer_role=viewer_role,
            source_code=source_code,
            allow_llm=allow_llm,
            previous_readiness_score=previous_readiness_score,
            clarifications=clar_list,
            stage_modes={
                "embedding": f"neural:{embedding_engine.model_name}" if embedding_engine.is_neural else "fallback:hash",
                "nli": f"neural:{nli_engine.model_name}" if nli_engine.is_neural else "fallback:lexical",
            },
        )

        while ctx.state not in {GraphState.COMPLETED, GraphState.FAILED}:
            ctx.steps_executed += 1
            if ctx.steps_executed > ctx.max_steps:
                ctx.state = GraphState.FAILED
                raise RuntimeError("Orchestrator exceeded maximum state transitions.")

            t_stage = time.perf_counter()

            # Stage 1: Validation & Prompt Injection Defense
            if ctx.state == GraphState.RECEIVED:
                if not ctx.original_request.strip():
                    ctx.state = GraphState.FAILED
                    raise ValueError("Project request text cannot be empty.")
                injections = detect_prompt_injection(ctx.effective_text)
                if injections:
                    ctx.prompt_injection_warnings = [
                        f"Neutralized untrusted instruction-like phrase in input: '{hit}'"
                        for hit in injections[:3]
                    ]
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_1_validate_input",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=f"Input length {len(ctx.original_request)} chars; injection warnings: {len(ctx.prompt_injection_warnings)}",
                    )
                )
                ctx.state = GraphState.VALIDATED

            # Stage 2: NLP, Multilingual & Hybrid Domain Profile
            elif ctx.state == GraphState.VALIDATED:
                ctx.nlp = analyze_nlp(ctx.effective_text, explicit_category=ctx.explicit_category)
                ctx.project_category = ctx.nlp.detected_category
                ctx.category_confidence = ctx.nlp.category_confidence
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_2_nlp_domain_profile",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=(
                            f"Category={ctx.project_category} (conf={ctx.category_confidence}); "
                            f"domain='{ctx.nlp.domain_profile.get('inferred_business_domain')}'; "
                            f"vague={len(ctx.nlp.vague_matches)}, negations={len(ctx.nlp.negations)}, "
                            f"undecided={len(ctx.nlp.undecided_matches)}, dates={len(ctx.nlp.dates)}"
                        ),
                    )
                )
                ctx.state = GraphState.NLP_ANALYZED

            # Stage 3: Hybrid RAG Retrieval
            elif ctx.state == GraphState.NLP_ANALYZED:
                ctx.domain_context = retrieve_domain_knowledge(
                    ctx.effective_text, ctx.project_category, top_k=6
                )
                if db is not None and ctx.project_id:
                    ctx.project_context = retrieve_project_memory(
                        db, ctx.project_id, ctx.effective_text, viewer_role=ctx.viewer_role, top_k=6
                    )
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_3_hybrid_rag_retrieval",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=f"Domain guidance hits={len(ctx.domain_context)}, authorized project memory hits={len(ctx.project_context)}",
                    )
                )
                ctx.state = GraphState.RAG_RETRIEVED

            # Stage 4: Dynamic Requirement Extraction + Immutable Backend Source Grounding + Priority Engine
            elif ctx.state == GraphState.RAG_RETRIEVED:
                assert ctx.nlp is not None
                segments = build_source_segments(ctx.effective_text, source_id=ctx.source_code)
                cands, llm_res, ext_fallback = await extract_requirements(
                    text=ctx.effective_text,
                    nlp=ctx.nlp,
                    project_category=ctx.project_category,
                    domain_context=ctx.domain_context,
                    project_context=ctx.project_context,
                    source_code=ctx.source_code,
                    allow_llm=ctx.allow_llm,
                    segments=segments,
                )
                cands = _sync_clarification_commitments(
                    candidates=cands,
                    clarifications=ctx.clarifications,
                    effective_text=ctx.effective_text,
                    source_code=ctx.source_code,
                )
                ctx.candidate_requirements = cands
                ctx.used_fallback = ext_fallback
                if llm_res and llm_res.ok and not ext_fallback:
                    ctx.provider_used = llm_res.provider
                    ctx.model_used = llm_res.model
                    ctx.prompt_tokens += llm_res.prompt_tokens
                    ctx.completion_tokens += llm_res.completion_tokens
                    ctx.stage_modes["extraction"] = f"live_{llm_res.provider}"
                    ctx.fallback_notice = None
                else:
                    ctx.provider_used = "deterministic_nlp_rag_fallback"
                    ctx.model_used = "briefready-v4-hybrid-fallback"
                    ctx.stage_modes["extraction"] = "deterministic_fallback"
                    reason = llm_res.error if llm_res else "LLM disabled by caller"
                    ctx.fallback_notice = (
                        f"Fallback mode active for LLM stages ({reason}). "
                        f"Pretrained neural embeddings ({embedding_engine.model_name}) and "
                        f"EvidenceTrace Neural NLI ({nli_engine.model_name}) remain active. "
                        "Start local Ollama (e.g., qwen2.5:3b) or set GEMINI_API_KEY for live LLM generation."
                    )
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_4_dynamic_extraction",
                        status="fallback" if ext_fallback else "ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=f"Extracted {len(cands)} candidates via {ctx.stage_modes['extraction']} with dynamic priority scoring",
                    )
                )
                ctx.state = GraphState.EXTRACTED

            # Stage 5: EvidenceTrace Exact Quote + Neural NLI Verification
            elif ctx.state == GraphState.EXTRACTED:
                verified, stats = verify_requirements(ctx.candidate_requirements, ctx.effective_text, use_neural_nli=True)
                ctx.verified_requirements = verified
                ctx.verification_stats = stats
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_5_evidencetrace_nli",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=(
                            f"Verified {stats['exact_quotes_valid']}/{stats['total_checked']} exact quotes; "
                            f"NLI={stats['nli_model']}; blocked contradictions={stats['contradictions_blocked']}, "
                            f"downgraded unsupported={stats['unsupported_downgraded']}"
                        ),
                    )
                )
                ctx.state = GraphState.VERIFIED

            # Stage 6: Semantic & Neural NLI Conflict Detection
            elif ctx.state == GraphState.VERIFIED:
                assert ctx.nlp is not None
                ctx.conflicts = detect_conflicts(
                    ctx.effective_text,
                    ctx.nlp,
                    ctx.verified_requirements,
                    clarifications=ctx.clarifications,
                )
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_6_conflict_detection",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=f"Detected {len(ctx.conflicts)} conflict(s)",
                    )
                )
                ctx.state = GraphState.CONFLICTS_CHECKED

            # Stage 7: Dynamic Context-Aware Clarification Engine
            elif ctx.state == GraphState.CONFLICTS_CHECKED:
                assert ctx.nlp is not None
                # Only attempt live LLM clarity if allow_llm AND extraction didn't fail due to unreachable provider
                can_try_clarity_llm = ctx.allow_llm and (not ctx.used_fallback)
                missing, questions, tracker, clarity_mode, clarity_llm = await identify_missing_and_questions(
                    text=ctx.effective_text,
                    project_category=ctx.project_category,
                    nlp=ctx.nlp,
                    requirements=ctx.verified_requirements,
                    conflicts=ctx.conflicts,
                    clarifications=ctx.clarifications,
                    domain_context=ctx.domain_context,
                    project_context=ctx.project_context,
                    allow_llm=can_try_clarity_llm,
                )
                ctx.missing_decisions = missing
                ctx.clarification_questions = questions
                ctx.decision_tracker = tracker
                ctx.stage_modes["clarification"] = clarity_mode
                if clarity_llm and clarity_llm.ok:
                    ctx.prompt_tokens += clarity_llm.prompt_tokens
                    ctx.completion_tokens += clarity_llm.completion_tokens
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_7_dynamic_clarity_engine",
                        status="fallback" if clarity_mode == "deterministic_fallback" else "ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=f"Generated {len(questions)} context-aware questions & {len(missing)} missing decisions via {clarity_mode}",
                    )
                )
                ctx.state = GraphState.CLARITY_GENERATED

            # Stage 8: Independent Critic / Audit & Bounded 1-Round Correction
            elif ctx.state == GraphState.CLARITY_GENERATED:
                assert ctx.decision_tracker is not None
                can_try_critic_llm = ctx.allow_llm and (not ctx.used_fallback)
                (
                    audited_reqs,
                    audited_miss,
                    audited_qs,
                    critic_summary,
                    critic_mode,
                ) = await run_independent_critic_and_correction(
                    original_text=ctx.effective_text,
                    requirements=ctx.verified_requirements,
                    missing_decisions=ctx.missing_decisions,
                    questions=ctx.clarification_questions,
                    conflicts=ctx.conflicts,
                    tracker=ctx.decision_tracker,
                    allow_llm_critic=can_try_critic_llm,
                )
                ctx.verified_requirements = audited_reqs
                ctx.missing_decisions = audited_miss
                ctx.clarification_questions = audited_qs
                ctx.critic_summary = critic_summary
                ctx.stage_modes["critic"] = critic_mode
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_8_independent_critic_correction",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=(
                            f"Mode={critic_mode}; issues_caught={critic_summary['issues_found_count']}, "
                            f"corrections_applied={critic_summary['corrections_applied_count']} (bounded max=1 round)"
                        ),
                    )
                )
                ctx.state = GraphState.CRITIC_AUDITED

            # Stage 9a: Context-Aware Readiness Scoring
            elif ctx.state == GraphState.CRITIC_AUDITED:
                assert ctx.nlp is not None
                ctx.readiness = compute_readiness(
                    requirements=ctx.verified_requirements,
                    missing_decisions=ctx.missing_decisions,
                    conflicts=ctx.conflicts,
                    not_applicable_dimensions=na_dims,
                    request_text=ctx.effective_text,
                    previous_score=ctx.previous_readiness_score,
                    resolved_decisions_count=len(answered_lines),
                    domain_profile=ctx.nlp.domain_profile,
                )
                if ctx.readiness.change_summary:
                    what_changed = ctx.readiness.change_summary + what_changed
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_9a_readiness_scoring",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=f"Readiness={ctx.readiness.score}% ({ctx.readiness.label})",
                    )
                )
                ctx.state = GraphState.READINESS_SCORED

            # Stage 9b: Confirmed-Only Project Brief Generation
            elif ctx.state == GraphState.READINESS_SCORED:
                kb = load_knowledge_base()
                deps = kb.get(ctx.project_category, {}).get("typical_dependencies", [])
                ctx.brief = generate_project_brief(
                    project_title=ctx.project_title,
                    project_category=ctx.project_category,
                    requirements=ctx.verified_requirements,
                    missing_decisions=ctx.missing_decisions,
                    clarification_questions=ctx.clarification_questions,
                    conflicts=ctx.conflicts,
                    domain_dependencies=deps,
                )
                ctx.stage_logs.append(
                    StageLogOut(
                        stage="stage_9b_brief_generation",
                        status="ok",
                        duration_ms=int((time.perf_counter() - t_stage) * 1000),
                        detail=f"Generated brief with {len(ctx.brief.deliverables_checklist)} confirmed-only deliverables",
                    )
                )
                ctx.state = GraphState.COMPLETED

        total_ms = int((time.perf_counter() - t_total) * 1000)
        assert ctx.readiness is not None and ctx.brief is not None and ctx.nlp is not None

        confirmed = [r for r in ctx.verified_requirements if r.status == "confirmed"]
        unclear = [r for r in ctx.verified_requirements if r.status == "unclear"]

        rag_summary = [
            {
                "layer": item.get("layer"),
                "title": item.get("title") or item.get("record_type"),
                "score": item.get("score"),
                "authority": item.get("authority", "authorized_project_memory"),
            }
            for item in (ctx.domain_context[:4] + ctx.project_context[:4])
        ]

        # Honest overall processing_mode: only report live/local if extraction AND/OR clarification actually ran live
        any_live = any(m.startswith("live_") for m in ctx.stage_modes.values())
        if any_live and not ctx.used_fallback:
            proc_mode = "local_model" if ctx.provider_used == "ollama" else "llm_enhanced"
        else:
            proc_mode = "deterministic_fallback"

        return AnalysisResultOut(
            original_request=ctx.original_request,
            project_category=ctx.project_category,
            detected_category_confidence=ctx.category_confidence,
            category_overridden=bool(ctx.explicit_category),
            requirements=ctx.verified_requirements,
            confirmed_requirements=confirmed,
            unclear_requirements=unclear,
            missing_decisions=ctx.missing_decisions,
            clarification_questions=ctx.clarification_questions,
            conflicts=ctx.conflicts,
            decision_states=ctx.decision_tracker.summarize_states() if ctx.decision_tracker else [],
            readiness=ctx.readiness,
            brief=ctx.brief,
            rag_context_used=rag_summary,
            metadata=AnalysisMetadataOut(
                correlation_id=ctx.correlation_id,
                provider_used=ctx.provider_used,
                model_used=ctx.model_used,
                processing_mode=proc_mode,  # type: ignore[arg-type]
                stage_modes=ctx.stage_modes,
                embedding_model=embedding_engine.model_name,
                embedding_is_neural=embedding_engine.is_neural,
                nli_model=nli_engine.model_name,
                nli_is_neural=nli_engine.is_neural,
                project_memory_hits=len(ctx.project_context),
                used_fallback=ctx.used_fallback,
                fallback_notice=ctx.fallback_notice,
                latency_ms=total_ms,
                prompt_tokens=ctx.prompt_tokens,
                completion_tokens=ctx.completion_tokens,
                prompt_injection_warnings=ctx.prompt_injection_warnings,
                critic_summary=ctx.critic_summary,
                domain_profile=ctx.nlp.domain_profile,
                what_changed=what_changed[:10],
                stage_logs=ctx.stage_logs,
            ),
        )


orchestrator = BriefReadyOrchestrator()
