"""Shared services for project persistence, analysis storage, progress calculation, and live SSE events."""

from __future__ import annotations

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.ai.agents.brief_agent import generate_project_brief, render_brief_markdown
from app.ai.agents.readiness_agent import compute_readiness
from app.ai.orchestrator import orchestrator
from app.ai.retrieval.rag_engine import index_project_record
from app.models.entities import (
    AnalysisRun,
    BriefApproval,
    BriefVersion,
    ClarificationAnswer,
    ClarificationQuestion,
    Milestone,
    Notification,
    Project,
    ProjectMember,
    Requirement,
    RequirementEvidence,
    SourceChunk,
    SourceDocument,
    Task,
    User,
)
from app.schemas.contracts import (
    AnalysisResultOut,
    ClarificationItemInput,
    ConflictOut,
    MissingDecisionOut,
    RequirementOut,
)
from app.security.auth import content_sha256


class ProjectEventBus:
    """Lightweight in-process pub/sub for real-time Server-Sent Events per project."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)

    def subscribe(self, project_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=50)
        self._subscribers[project_id].add(q)
        return q

    def unsubscribe(self, project_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers[project_id].discard(q)

    def publish(self, project_id: str, event_type: str, payload: dict[str, Any]) -> None:
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        msg = {
            "event": event_type,
            "project_id": project_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "data": payload,
        }
        for q in list(self._subscribers.get(project_id, set())):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self._subscribers[project_id].discard(q)


event_bus = ProjectEventBus()


def notify_project_members(
    db: Session,
    project_id: str,
    exclude_user_id: Optional[str],
    kind: str,
    title: str,
    message: str,
) -> None:
    members = db.query(ProjectMember).filter(ProjectMember.project_id == project_id).all()
    for m in members:
        if exclude_user_id and m.user_id == exclude_user_id:
            continue
        db.add(
            Notification(
                user_id=m.user_id,
                project_id=project_id,
                kind=kind,
                title=title,
                message=message,
            )
        )


def compute_project_progress(db: Session, project_id: str, viewer_role: str = "freelancer") -> dict[str, Any]:
    """Derive actual project execution progress strictly from persisted tasks & milestones."""
    query = db.query(Task).filter(Task.project_id == project_id, Task.is_applicable.is_(True))
    if viewer_role != "freelancer":
        query = query.filter(Task.customer_visible.is_(True))
    tasks = query.all()

    total_tasks = len(tasks)
    completed_tasks = [t for t in tasks if t.status == "completed"]
    in_progress_tasks = [t for t in tasks if t.status == "in_progress"]
    blocked_tasks = [t for t in tasks if t.status == "blocked"]
    under_review_tasks = [t for t in tasks if t.status == "under_review"]
    pending_tasks = [t for t in tasks if t.status == "not_started"]

    total_weight = sum(float(t.weight or 1.0) for t in tasks)
    completed_weight = sum(float(t.weight or 1.0) for t in completed_tasks)

    unweighted_pct = round((len(completed_tasks) / total_tasks) * 100.0, 1) if total_tasks else 0.0
    weighted_pct = round((completed_weight / total_weight) * 100.0, 1) if total_weight > 0 else 0.0

    milestones = (
        db.query(Milestone)
        .filter(Milestone.project_id == project_id)
        .order_by(Milestone.sequence_order.asc())
        .all()
    )
    completed_ms = [m for m in milestones if m.status == "completed"]
    current_ms = next((m for m in milestones if m.status == "in_progress"), None) or next(
        (m for m in milestones if m.status == "not_started"), None
    )
    upcoming_ms = None
    if current_ms:
        idx = milestones.index(current_ms)
        if idx + 1 < len(milestones):
            upcoming_ms = milestones[idx + 1]

    project = db.query(Project).filter(Project.id == project_id).first()

    # Plain-language customer-friendly progress summary derived strictly from actual task state (Section 24)
    summary_parts: list[str] = []
    if completed_tasks:
        done_names = ", ".join(t.title.replace("Implement: ", "") for t in completed_tasks[:3])
        summary_parts.append(f"{done_names} {'is' if len(completed_tasks) == 1 else 'are'} complete.")
    if in_progress_tasks:
        wip_names = ", ".join(t.title.replace("Implement: ", "") for t in in_progress_tasks[:2])
        summary_parts.append(f"{wip_names} {'is' if len(in_progress_tasks) == 1 else 'are'} currently in progress.")
    if blocked_tasks:
        blk_names = ", ".join(t.title.replace("Implement: ", "") for t in blocked_tasks[:2])
        summary_parts.append(f"Attention needed on blocked item(s): {blk_names}.")
    if not summary_parts:
        summary_parts.append(
            "Execution plan created; tasks have not started yet." if total_tasks > 0 else "No execution tasks scheduled yet."
        )

    return {
        "project_id": project_id,
        "execution_progress_pct": weighted_pct,
        "unweighted_progress_pct": unweighted_pct,
        "formula": "sum(completed_applicable_task_weights) / sum(total_applicable_task_weights) * 100",
        "progress_summary": " ".join(summary_parts),
        "requirement_readiness_pct": project.readiness_score if project else 0.0,
        "total_tasks": total_tasks,
        "completed_tasks": len(completed_tasks),
        "in_progress_tasks": len(in_progress_tasks),
        "under_review_tasks": len(under_review_tasks),
        "pending_tasks": len(pending_tasks),
        "blocked_tasks": len(blocked_tasks),
        "total_milestones": len(milestones),
        "completed_milestones": len(completed_ms),
        "current_milestone": (
            {"id": current_ms.id, "title": current_ms.title, "status": current_ms.status, "target_date": current_ms.target_date}
            if current_ms
            else None
        ),
        "upcoming_milestone": (
            {"id": upcoming_ms.id, "title": upcoming_ms.title, "status": upcoming_ms.status, "target_date": upcoming_ms.target_date}
            if upcoming_ms
            else None
        ),
        "expected_delivery": project.expected_delivery if project else None,
    }


async def run_and_persist_project_analysis(
    db: Session,
    project: Project,
    triggered_by: Optional[User] = None,
    viewer_role: str = "freelancer",
) -> AnalysisResultOut:
    """Execute the full multi-agent orchestrator over persisted project sources & answers and store results."""
    sources = (
        db.query(SourceDocument)
        .filter(SourceDocument.project_id == project.id)
        .order_by(SourceDocument.created_at.asc())
        .all()
    )
    if not sources:
        raise ValueError("Project has no source documents to analyse.")

    primary_src = sources[0]
    active_sources = [
        s for s in sources
        if s.source_type != "clarification_answer"
        and s.extraction_status != "error"
        and (s.content_text or "").strip()
    ]
    if not active_sources:
        active_sources = [primary_src]

    # Combine all verified project sources while keeping SRC-001 unmodified in DB
    combined_source_text = "\n\n".join(s.content_text for s in active_sources)
    if not combined_source_text.strip():
        combined_source_text = primary_src.content_text

    # Precompute source chunk lookup for accurate EvidenceTrace attribution (source_code + filename + page_number!)
    source_chunks_by_doc: dict[str, list[SourceChunk]] = defaultdict(list)
    for ch in db.query(SourceChunk).filter(SourceChunk.project_id == project.id).all():
        source_chunks_by_doc[ch.source_id].append(ch)

    def _resolve_evidence_source(quote: str) -> tuple[SourceDocument, int, int, int]:
        q_clean = (quote or "").strip()
        if q_clean:
            q_low = q_clean.lower()
            for src_doc in active_sources:
                doc_txt = src_doc.content_text or ""
                idx = doc_txt.find(q_clean)
                if idx == -1:
                    idx = doc_txt.lower().find(q_low)
                if idx != -1:
                    # Find matching page_number from SourceChunk offsets when available
                    page_num = 1
                    for ch in source_chunks_by_doc.get(src_doc.id, []):
                        if ch.char_start <= idx <= max(ch.char_end, ch.char_start):
                            page_num = ch.page_number or 1
                            break
                    return src_doc, idx, idx + len(q_clean), page_num
        return primary_src, -1, -1, 1

    # Collect persisted clarification answers
    answers = (
        db.query(ClarificationAnswer)
        .filter(ClarificationAnswer.project_id == project.id)
        .order_by(ClarificationAnswer.created_at.asc())
        .all()
    )
    q_map = {
        q.id: q
        for q in db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    }
    clar_inputs: list[ClarificationItemInput] = []
    for ans in answers:
        q = q_map.get(ans.question_id)
        clar_inputs.append(
            ClarificationItemInput(
                question_id=ans.question_id,
                question=q.question_text if q else "Clarification",
                answer=ans.answer_text,
                answer_type=ans.answer_type if ans.answer_type in {"yes", "no", "not_sure", "custom", "decide_later", "not_applicable", "skipped"} else "custom",  # type: ignore[arg-type]
            )
        )

    prev_score = float(project.readiness_score) if project.readiness_score and answers else None
    explicit_cat = None if (not project.category or project.category == "auto") else project.category
    result = await orchestrator.run_analysis(
        request_text=combined_source_text,
        explicit_category=explicit_cat,
        project_title=project.title,
        clarifications=clar_inputs,
        db=db,
        project_id=project.id,
        viewer_role=viewer_role,
        source_code=primary_src.source_code,
        previous_readiness_score=prev_score,
    )
    if result.project_category and (not project.category or project.category == "auto" or project.category != result.project_category):
        project.category = result.project_category

    # Save AnalysisRun audit record
    run = AnalysisRun(
        project_id=project.id,
        correlation_id=result.metadata.correlation_id,
        provider_used=result.metadata.provider_used,
        model_used=result.metadata.model_used,
        processing_mode=result.metadata.processing_mode,
        stage_modes=result.metadata.stage_modes,
        critic_summary=result.metadata.critic_summary,
        domain_profile=result.metadata.domain_profile,
        embedding_model=result.metadata.embedding_model,
        nli_model=result.metadata.nli_model,
        used_fallback=result.metadata.used_fallback,
        status="completed",
        latency_ms=result.metadata.latency_ms,
        prompt_tokens=result.metadata.prompt_tokens,
        completion_tokens=result.metadata.completion_tokens,
        stage_logs=[s.model_dump() for s in result.metadata.stage_logs],
        conflicts=[c.model_dump() for c in result.conflicts],
        warnings=result.metadata.prompt_injection_warnings,
    )
    db.add(run)

    # Preserve human-corrected requirements; refresh AI-generated ones
    existing_reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    human_titles = {r.title.lower() for r in existing_reqs if r.human_corrected}
    for r in existing_reqs:
        if not r.human_corrected:
            db.delete(r)
    db.flush()

    for r_out in result.requirements:
        if r_out.title.lower() in human_titles:
            continue
        req = Requirement(
            project_id=project.id,
            req_code=r_out.req_code,
            title=r_out.title,
            description=r_out.description,
            category=r_out.category,
            requirement_type=r_out.requirement_type,
            status=r_out.status,
            priority=r_out.priority,
            priority_source=r_out.priority_source,
            priority_justification=r_out.priority_justification,
            verification_label=r_out.verification_label,
            uncertainty_reason=r_out.uncertainty_reason,
            semantic_support=r_out.semantic_support,
            requires_human_review=r_out.requires_human_review,
            human_corrected=False,
            provenance=r_out.provenance,
        )
        db.add(req)
        db.flush()
        if r_out.source_quote:
            matched_src, local_start, local_end, matched_page = _resolve_evidence_source(r_out.source_quote)
            ev_start = local_start if matched_src.id == primary_src.id and local_start >= 0 else (
                r_out.source_start if matched_src.id == primary_src.id else local_start
            )
            ev_end = local_end if matched_src.id == primary_src.id and local_end > 0 else (
                r_out.source_end if matched_src.id == primary_src.id else local_end
            )
            ev = RequirementEvidence(
                requirement_id=req.id,
                source_id=matched_src.id,
                source_code=matched_src.source_code,
                source_quote=r_out.source_quote,
                char_start=ev_start,
                char_end=ev_end,
                page_number=matched_page,
                exact_match_verified=r_out.exact_match_verified,
                nli_label="contradiction" if r_out.semantic_support == "contradicted" else ("entailment" if r_out.semantic_support == "supported" else "neutral"),
                nli_confidence=0.95 if r_out.exact_match_verified and r_out.semantic_support == "supported" else 0.55,
            )
            db.add(ev)
        index_project_record(
            db,
            project.id,
            "requirement",
            req.id,
            f"[{req.status.upper()}] {req.title}: {req.description} (Quote: {r_out.source_quote or 'none'})",
            visibility="shared",
        )

    # Refresh open AI-generated questions while preserving answered, pending (uncertain), skipped & N/A questions!
    existing_qs = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    preserved_qs = [q for q in existing_qs if q.status != "open"]
    preserved_decision_ids = {q.decision_id for q in preserved_qs if q.decision_id}
    preserved_q_texts = {q.question_text.lower()[:45] for q in preserved_qs}
    for q in existing_qs:
        if q.status == "open":
            db.delete(q)
    db.flush()

    q_num = len(preserved_qs) + 1
    for q_out in result.clarification_questions:
        if (q_out.decision_id and q_out.decision_id in preserved_decision_ids) or (
            q_out.question.lower()[:45] in preserved_q_texts
        ):
            continue
        db.add(
            ClarificationQuestion(
                project_id=project.id,
                question_code=f"Q-{q_num:03d}",
                decision_id=q_out.decision_id or q_out.id,
                question_text=q_out.question,
                simple_question_text=q_out.simple_question,
                reason=q_out.reason,
                dimension=q_out.dimension,
                priority=q_out.priority,
                priority_justification=q_out.priority_justification,
                affected_deliverables=q_out.affected_deliverables,
                related_requirement_ids=q_out.related_requirement_ids,
                generation_mode=q_out.generation_mode,
                status="open",
                suggested_options=q_out.suggested_options,
            )
        )
        q_num += 1

    # Update project readiness
    project.readiness_score = result.readiness.score
    project.readiness_breakdown = result.readiness.model_dump()
    if result.brief.deadline and result.brief.deadline != "To be confirmed":
        cur_exp = (project.expected_delivery or "").strip().lower()
        if not cur_exp or cur_exp in {"to be confirmed", "tbd", "asap", "soon", "urgent", "quickly"}:
            project.expected_delivery = result.brief.deadline[:120]

    # Create or update draft brief version (NEVER modify an approved brief version!)
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    brief_dict = result.brief.model_dump()
    brief_md = result.brief.markdown
    new_brief_hash = content_sha256(brief_md)
    src_refs = [s.source_code for s in sources]

    if latest_brief is None:
        bv = BriefVersion(
            project_id=project.id,
            version_number=1,
            label="Draft v1",
            status="draft",
            content_json=brief_dict,
            markdown_text=brief_md,
            content_hash=new_brief_hash,
            source_references=src_refs,
            created_by_id=triggered_by.id if triggered_by else None,
            created_by_label=triggered_by.full_name if triggered_by else "BriefReady AI Engine",
        )
        db.add(bv)
    elif latest_brief.status == "draft":
        latest_brief.content_json = brief_dict
        latest_brief.markdown_text = brief_md
        latest_brief.content_hash = new_brief_hash
        latest_brief.source_references = src_refs
    elif latest_brief.content_hash == new_brief_hash:
        # Identical content to current under_review/approved brief -> keep existing version & approvals intact!
        pass
    else:
        # Approved or under_review baseline exists with changed scope -> create a NEW revised draft version without mutating the prior baseline!
        next_ver = latest_brief.version_number + 1
        bv = BriefVersion(
            project_id=project.id,
            version_number=next_ver,
            label=f"Revised Draft v{next_ver}",
            status="draft",
            content_json=brief_dict,
            markdown_text=brief_md,
            content_hash=new_brief_hash,
            source_references=src_refs,
            created_by_id=triggered_by.id if triggered_by else None,
            created_by_label=triggered_by.full_name if triggered_by else "BriefReady AI Engine",
        )
        db.add(bv)

    index_project_record(
        db,
        project.id,
        "brief",
        project.id,
        brief_md[:2500],
        visibility="shared",
    )

    db.commit()
    try:
        from app.ai.agents.briefdna_engine import sync_project_graph
        sync_project_graph(db, project.id)
        db.commit()
    except Exception:
        db.rollback()
    event_bus.publish(
        project.id,
        "analysis_updated",
        {"readiness_score": project.readiness_score, "correlation_id": result.metadata.correlation_id},
    )
    return result


def serialize_requirement(req: Requirement) -> dict[str, Any]:
    ev = req.evidences[0] if req.evidences else None
    src_title = None
    src_filename = None
    src_type = None
    if ev and ev.source_id and req.project and req.project.sources:
        matched = next((s for s in req.project.sources if s.id == ev.source_id), None)
        if matched:
            src_title = matched.title
            src_filename = matched.filename
            src_type = matched.source_type
    return {
        "id": req.id,
        "req_code": req.req_code,
        "title": req.title,
        "description": req.description,
        "category": req.category,
        "requirement_type": req.requirement_type,
        "status": req.status,
        "priority": req.priority,
        "priority_source": getattr(req, "priority_source", "ai_suggested"),
        "priority_justification": getattr(req, "priority_justification", None),
        "verification_label": getattr(req, "verification_label", "Needs review"),
        "source_id": ev.source_code if ev else None,
        "source_title": src_title,
        "source_filename": src_filename,
        "source_type": src_type,
        "source_quote": ev.source_quote if ev else None,
        "source_start": ev.char_start if ev else -1,
        "source_end": ev.char_end if ev else -1,
        "page_number": ev.page_number if ev else 1,
        "exact_match_verified": ev.exact_match_verified if ev else False,
        "semantic_support": req.semantic_support,
        "uncertainty_reason": req.uncertainty_reason,
        "requires_human_review": req.requires_human_review,
        "human_corrected": req.human_corrected,
        "provenance": req.provenance,
    }


def compute_brief_approval_stage(bv: BriefVersion) -> str:
    """Return one of the 5 explicit brief approval stages derived strictly from DB records."""
    if bv.status == "superseded":
        return "superseded"
    roles = {a.user_role for a in (bv.approvals or [])}
    if bv.status == "approved" or {"freelancer", "customer"}.issubset(roles):
        return "mutually_approved"
    if "freelancer" in roles and "customer" not in roles:
        return "awaiting_customer_approval"
    if "customer" in roles and "freelancer" not in roles:
        return "awaiting_freelancer_approval"
    return "draft"


def compute_project_journey(db: Session, project: Project, viewer_role: str = "freelancer") -> dict[str, Any]:
    """Derive the 7-stage guided project journey & next recommended action strictly from persisted DB records."""
    from app.models.entities import AlignmentRun, PerspectiveSubmission

    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    qs = db.query(ClarificationQuestion).filter(ClarificationQuestion.project_id == project.id).all()
    briefs = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .all()
    )
    latest_brief = briefs[0] if briefs else None
    has_approved_brief = any(compute_brief_approval_stage(b) == "mutually_approved" for b in briefs)
    latest_stage = compute_brief_approval_stage(latest_brief) if latest_brief else "draft"

    subs = db.query(PerspectiveSubmission).filter(
        PerspectiveSubmission.project_id == project.id,
        PerspectiveSubmission.status == "submitted",
    ).all()
    sub_roles = {s.role for s in subs}
    latest_align = (
        db.query(AlignmentRun)
        .filter(AlignmentRun.project_id == project.id)
        .order_by(AlignmentRun.created_at.desc())
        .first()
    )
    unresolved_align_conflicts = 0
    unresolved_align_findings = 0
    latest_align_score: Optional[float] = None
    if latest_align and not latest_align.is_stale and {"freelancer", "customer"}.issubset(sub_roles):
        latest_align_score = float(latest_align.alignment_score)
        unresolved_align_conflicts = sum(
            1 for f in latest_align.findings if f.alignment_status == "conflicting"
        )
        unresolved_align_findings = sum(
            1 for f in latest_align.findings if f.alignment_status not in {"aligned", "resolved"}
        )

    progress = compute_project_progress(db, project.id, viewer_role=viewer_role)
    total_tasks = int(progress["total_tasks"])
    completed_tasks = int(progress["completed_tasks"])
    in_progress_tasks = int(progress["in_progress_tasks"])

    confirmed_reqs = [r for r in reqs if r.status == "confirmed"]
    open_or_pending_qs = [q for q in qs if q.status in {"open", "pending"}]

    s1_done = True
    s2_done = len(confirmed_reqs) > 0
    s3_done = s2_done and len(open_or_pending_qs) == 0
    s4_done = (
        ({"freelancer", "customer"}.issubset(sub_roles) and unresolved_align_conflicts == 0)
        or has_approved_brief
    )
    s5_done = has_approved_brief
    s6_done = total_tasks > 0 and (completed_tasks > 0 or in_progress_tasks > 0 or project.status in {"active", "completed"})
    s7_done = (total_tasks > 0 and completed_tasks == total_tasks and s5_done) or project.status == "completed"

    stages = [
        {
            "key": "project_created",
            "label": "Project created",
            "status": "completed" if s1_done else "upcoming",
            "freelancer_section": "overview",
            "customer_section": "overview",
        },
        {
            "key": "requirements_understood",
            "label": "Requirements understood",
            "status": "completed" if s2_done else "current",
            "freelancer_section": "requirements",
            "customer_section": "overview",
        },
        {
            "key": "questions_clarified",
            "label": "Questions clarified",
            "status": "completed" if s3_done else ("current" if s2_done else "upcoming"),
            "freelancer_section": "requirements",
            "customer_section": "questions",
        },
        {
            "key": "expectations_aligned",
            "label": "Expectations aligned",
            "status": "completed" if s4_done else ("current" if s3_done else "upcoming"),
            "freelancer_section": "alignment",
            "customer_section": "questions",
        },
        {
            "key": "brief_approved",
            "label": "Brief approved",
            "status": "completed" if s5_done else ("current" if s4_done else "upcoming"),
            "freelancer_section": "alignment",
            "customer_section": "brief",
        },
        {
            "key": "work_in_progress",
            "label": "Work in progress",
            "status": "completed" if s7_done else ("current" if (s5_done or s6_done) else "upcoming"),
            "freelancer_section": "execution",
            "customer_section": "progress",
        },
        {
            "key": "project_completed",
            "label": "Project completed",
            "status": "completed" if s7_done else "upcoming",
            "freelancer_section": "execution",
            "customer_section": "progress",
        },
    ]

    # Determine role-appropriate Next Recommended Action from real DB state
    if viewer_role == "customer":
        if open_or_pending_qs:
            next_action = {
                "title": f"Answer {len(open_or_pending_qs)} open question{'s' if len(open_or_pending_qs) != 1 else ''}",
                "description": "Quick answers help finalize your project scope accurately before work begins.",
                "cta_label": "Continue to Questions",
                "target_section": "questions",
            }
        elif "customer" not in sub_roles and not has_approved_brief:
            next_action = {
                "title": "Share your independent project expectations",
                "description": "Describe your understanding in plain words so AlignAI can check alignment with your freelancer.",
                "cta_label": "Continue to Expectations",
                "target_section": "questions",
            }
        elif unresolved_align_conflicts > 0:
            next_action = {
                "title": f"Resolve {unresolved_align_conflicts} expectation mismatch{'es' if unresolved_align_conflicts != 1 else ''}",
                "description": "Review the neutral AI Scope Mediator options and agree on clear scope wording.",
                "cta_label": "Review Mismatches",
                "target_section": "questions",
            }
        elif latest_brief and latest_stage in {"draft", "awaiting_customer_approval"}:
            next_action = {
                "title": f"Review and approve {latest_brief.label}",
                "description": (
                    "Your freelancer has already approved this draft. Review and approve to lock the project baseline."
                    if latest_stage == "awaiting_customer_approval"
                    else "Review the plain-language project brief and record your approval."
                ),
                "cta_label": "Continue to Project Brief",
                "target_section": "brief",
            }
        elif latest_brief and latest_stage == "awaiting_freelancer_approval":
            next_action = {
                "title": "Waiting for freelancer approval",
                "description": "You have approved the current brief version. Track updates or share feedback meanwhile.",
                "cta_label": "View Progress & Feedback",
                "target_section": "progress",
            }
        else:
            next_action = {
                "title": "Track project progress & milestones",
                "description": progress["progress_summary"],
                "cta_label": "View Progress & Feedback",
                "target_section": "progress",
            }
    else:
        members = db.query(ProjectMember).filter(ProjectMember.project_id == project.id).all()
        customer_joined = any(m.role == "customer" for m in members)
        if not customer_joined and open_or_pending_qs:
            next_action = {
                "title": "Invite your customer to clarify open questions",
                "description": f"{len(open_or_pending_qs)} decision(s) need customer input before brief sign-off.",
                "cta_label": "Invite Customer",
                "target_section": "collaboration",
            }
        elif latest_brief and latest_stage in {"draft", "awaiting_freelancer_approval"}:
            next_action = {
                "title": f"Review & approve {latest_brief.label}",
                "description": (
                    "The customer approved this draft. Record your freelancer approval to finalize the baseline."
                    if latest_stage == "awaiting_freelancer_approval"
                    else "Review requirements and approve the brief draft to move into execution."
                ),
                "cta_label": "Review & Approve Brief",
                "target_section": "alignment",
            }
        elif unresolved_align_conflicts > 0:
            next_action = {
                "title": f"Mediate {unresolved_align_conflicts} expectation conflict{'s' if unresolved_align_conflicts != 1 else ''}",
                "description": "Use AI Scope Mediator to resolve mismatched expectations with the customer.",
                "cta_label": "Open Alignment",
                "target_section": "alignment",
            }
        elif total_tasks == 0:
            next_action = {
                "title": "Generate AI Execution Plan & tasks",
                "description": "Turn confirmed requirements into trackable milestones and weighted tasks.",
                "cta_label": "Open Execution Plan",
                "target_section": "execution",
            }
        elif not s7_done:
            next_action = {
                "title": "Update project task progress",
                "description": f"{completed_tasks}/{total_tasks} tasks completed ({progress['execution_progress_pct']}%). Keep your customer updated.",
                "cta_label": "Update Progress",
                "target_section": "execution",
            }
        else:
            next_action = {
                "title": "Project delivery completed",
                "description": "All scheduled tasks are complete and the brief baseline is mutually approved.",
                "cta_label": "Review Execution Summary",
                "target_section": "execution",
            }

    return {
        "stages": stages,
        "next_recommended_action": next_action,
        "pending_decisions_count": len(open_or_pending_qs),
        "unresolved_conflicts_count": unresolved_align_conflicts,
        "unresolved_alignment_findings": unresolved_align_findings,
        "alignment_score": latest_align_score,
        "both_perspectives_submitted": {"freelancer", "customer"}.issubset(sub_roles),
        "latest_brief_approval_stage": latest_stage,
    }


def serialize_brief(bv: BriefVersion) -> dict[str, Any]:
    return {
        "id": bv.id,
        "project_id": bv.project_id,
        "version_number": bv.version_number,
        "label": bv.label,
        "status": bv.status,
        "approval_stage": compute_brief_approval_stage(bv),
        "content_json": bv.content_json,
        "markdown_text": bv.markdown_text,
        "content_hash": bv.content_hash,
        "source_references": bv.source_references,
        "created_by_label": bv.created_by_label,
        "created_at": bv.created_at.isoformat() if bv.created_at else None,
        "approvals": [
            {
                "id": a.id,
                "user_id": a.user_id,
                "user_role": a.user_role,
                "user_name": a.user_name,
                "note": a.note,
                "approved_at": a.approved_at.isoformat() if a.approved_at else None,
            }
            for a in bv.approvals
        ],
    }
