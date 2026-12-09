"""BriefAI V3 Project Assistant — Authorized Dynamic Project-Scoped Q&A.

Retrieves real authorised project records ONLY (strictly enforcing project_id and viewer_role
visibility — freelancer private notes are NEVER retrieved or exposed to customers).
Primary path: Live LLM grounded strictly on verified DB records + Hybrid RAG memory.
Offline fallback: Dynamic RAG-grounded synthesis directly from matching project records and
entities rather than brittle fixed keyword templates.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.ai.agents.briefdna_engine import graph_rag_retrieve
from app.ai.providers.llm_provider import llm_provider
from app.ai.retrieval.rag_engine import retrieve_project_memory
from app.models.entities import (
    AcceptanceCriterion,
    BriefVersion,
    ChangeRequest,
    ClarificationQuestion,
    CrossDocumentConflict,
    Milestone,
    Project,
    ProjectAcceptance,
    Requirement,
    ScopeSimulation,
    Task,
    VerificationRun,
)


async def answer_project_question(
    db: Session,
    project: Project,
    viewer_role: str,
    question: str,
) -> dict[str, Any]:
    """Answer freelancer or customer questions strictly from persisted, authorized project records."""
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    open_qs = (
        db.query(ClarificationQuestion)
        .filter(ClarificationQuestion.project_id == project.id, ClarificationQuestion.status == "open")
        .all()
    )
    answered_qs = (
        db.query(ClarificationQuestion)
        .filter(ClarificationQuestion.project_id == project.id, ClarificationQuestion.status == "answered")
        .all()
    )
    tasks = db.query(Task).filter(Task.project_id == project.id, Task.is_applicable.is_(True)).all()
    if viewer_role != "freelancer":
        tasks = [t for t in tasks if t.customer_visible]
    milestones = (
        db.query(Milestone)
        .filter(Milestone.project_id == project.id)
        .order_by(Milestone.sequence_order.asc())
        .all()
    )
    changes = db.query(ChangeRequest).filter(ChangeRequest.project_id == project.id).all()
    latest_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )

    rag_hits = retrieve_project_memory(db, project.id, question, viewer_role=viewer_role, top_k=6)

    # V7 BriefDNA GraphRAG bounded traversal (strictly authorized for project_id + viewer_role)
    graph_rag_ctx: dict[str, Any] = {"graph_context_text": "", "graph_trace": []}
    try:
        graph_rag_ctx = graph_rag_retrieve(
            db,
            project.id,
            question,
            viewer_role=viewer_role,
            max_depth=2,
            max_nodes=14,
        )
    except Exception:
        graph_rag_ctx = {"graph_context_text": "", "graph_trace": []}

    # V7 Authorized BriefDNA conflicts, Scope Simulator & DoneProof summaries
    unresolved_doc_conflicts = (
        db.query(CrossDocumentConflict)
        .filter(
            CrossDocumentConflict.project_id == project.id,
            CrossDocumentConflict.status == "open",
        )
        .all()
    )
    latest_sims = (
        db.query(ScopeSimulation)
        .filter(ScopeSimulation.project_id == project.id)
        .order_by(ScopeSimulation.created_at.desc())
        .limit(3)
        .all()
    )
    latest_vrun = (
        db.query(VerificationRun)
        .filter(VerificationRun.project_id == project.id)
        .order_by(VerificationRun.created_at.desc())
        .first()
    )
    criteria_count = (
        db.query(AcceptanceCriterion)
        .filter(AcceptanceCriterion.project_id == project.id)
        .count()
    )
    latest_acceptance = (
        db.query(ProjectAcceptance)
        .filter(ProjectAcceptance.project_id == project.id)
        .order_by(ProjectAcceptance.created_at.desc())
        .first()
    )

    confirmed = [r for r in reqs if r.status == "confirmed" and r.requirement_type != "negative_constraint"]
    exclusions = [r for r in reqs if r.requirement_type == "negative_constraint"]
    unclear = [r for r in reqs if r.status == "unclear"]
    completed_tasks = [t for t in tasks if t.status == "completed"]
    in_prog_tasks = [t for t in tasks if t.status == "in_progress"]
    blocked_tasks = [t for t in tasks if t.status == "blocked"]
    progress_pct = round((len(completed_tasks) / len(tasks)) * 100.0, 1) if tasks else 0.0
    next_ms = next((m for m in milestones if m.status != "completed"), None)

    facts_block = (
        f"Project: {project.title} (Category: {project.category}, Status: {project.status}, Readiness: {project.readiness_score}%)\n"
        f"Expected Delivery: {project.expected_delivery or 'To be confirmed'}\n"
        f"Confirmed Requirements ({len(confirmed)}): {', '.join(f'{r.req_code}: {r.title}' for r in confirmed) or 'None yet'}\n"
        f"Explicit Exclusions ({len(exclusions)}): {', '.join(r.title for r in exclusions) or 'None'}\n"
        f"Unclear Requirements ({len(unclear)}): {', '.join(r.title for r in unclear) or 'None'}\n"
        f"Open Clarification Questions ({len(open_qs)}): {'; '.join(q.simple_question_text if viewer_role != 'freelancer' else q.question_text for q in open_qs[:6]) or 'None'}\n"
        f"Answered Clarification Questions ({len(answered_qs)}): {len(answered_qs)}\n"
        f"Tasks Progress: {len(completed_tasks)}/{len(tasks)} completed ({progress_pct}%). In progress: {', '.join(t.title for t in in_prog_tasks) or 'None'}. Blocked: {', '.join(t.title for t in blocked_tasks) or 'None'}\n"
        f"Next Milestone: {next_ms.title if next_ms else 'All milestones completed or none created'}\n"
        f"Latest Brief Version: {latest_brief.label + ' (' + latest_brief.status + ')' if latest_brief else 'None'}\n"
        f"Change Requests ({len(changes)}): {', '.join(f'{c.classification} [{c.status}]: {c.request_text[:60]}' for c in changes[:4]) or 'None'}\n"
        f"BriefDNA Unresolved Cross-Document Conflicts: {len(unresolved_doc_conflicts)}"
        + (
            " (" + "; ".join(f"{c.conflict_type}: {c.explanation[:80]}" for c in unresolved_doc_conflicts[:3]) + ")"
            if unresolved_doc_conflicts
            else ""
        )
        + "\n"
        f"Scope Simulations ({len(latest_sims)} recent): "
        + (
            "; ".join(
                f"{s.title} [{s.status}] (effort delta={(s.calculation_json or {}).get('delta_effort_hours')}h, timeline delta={(s.calculation_json or {}).get('delta_working_days')}d)"
                for s in latest_sims
            )
            if latest_sims
            else "None"
        )
        + "\n"
        f"DoneProof Verification: {criteria_count} acceptance criteria. "
        + (
            f"Latest run engine={latest_vrun.browser_engine_used}, summary={latest_vrun.summary_json}. "
            if latest_vrun
            else "No verification run yet. "
        )
        + (
            f"Final Acceptance: {latest_acceptance.decision} by {latest_acceptance.accepted_by_name} ({latest_acceptance.accepted_by_role}).\n"
            if latest_acceptance
            else "Final Acceptance: Pending.\n"
        )
    )

    sources = [
        {"type": hit["record_type"], "id": hit["record_id"], "snippet": hit["content"][:180]}
        for hit in rag_hits
    ]

    # 1. Primary path: Live LLM grounded strictly in verified authorized project memory + BriefDNA GraphRAG
    sys_prompt = (
        "You are BriefAI, BriefReady's V7 authorized project assistant powered by BriefDNA GraphRAG. "
        "Answer ONLY using the verified project facts, BriefDNA Knowledge Graph traversal context, and retrieved memory provided. "
        "NEVER invent delivery dates, completed work, approvals, simulations, verification results, or unstated requirements. "
        "Cite the relevant record types/codes (e.g., REQ-001, SRC-001, brief version, task name, simulation title, or DoneProof AC code) when answering. "
        "If the requested detail is not in the project records, explicitly say 'To be confirmed' or that it is not yet recorded. "
        f"Tailor tone for a {viewer_role} (use plain, jargon-free language for customers)."
    )
    graph_section = (
        f"\n\nBriefDNA GraphRAG Subgraph Context:\n{graph_rag_ctx.get('graph_context_text', '')[:2600]}"
        if graph_rag_ctx.get("graph_context_text")
        else ""
    )
    user_prompt = (
        f"Verified Project Facts:\n{facts_block}\n\n"
        f"Retrieved Authorized Memory ({len(rag_hits)} records):\n"
        + "\n".join(f"- [{h['record_type']}] {h['content'][:220]}" for h in rag_hits)
        + graph_section
        + f"\n\nUser Question: {question}"
    )

    llm_res = await llm_provider.generate_text(sys_prompt, user_prompt, temperature=0.1)
    if llm_res.ok and llm_res.content.strip():
        return {
            "answer": llm_res.content.strip(),
            "provider_used": llm_res.provider,
            "model_used": llm_res.model,
            "processing_mode": f"live_{llm_res.provider}",
            "used_fallback": False,
            "sources": sources,
            "graph_trace": graph_rag_ctx.get("graph_trace", []),
        }

    # 2. Dynamic RAG + Entity-Grounded Offline Synthesis (no rigid static reply strings)
    q_low = question.lower()
    q_toks = {t for t in re.findall(r"[a-z0-9]+", q_low) if len(t) >= 3}
    sections: list[str] = []

    if re.search(r"\b(?:exclude|excluded|out\s+of\s+scope|not\s+included|no\s+online)\b", q_low):
        if exclusions:
            sections.append("Explicitly excluded from scope: " + "; ".join(f"{r.title}" for r in exclusions) + ".")
        else:
            sections.append("No explicit scope exclusions are recorded yet.")

    if re.search(r"\b(?:missing|open|question|clarif|unresolved|pending|unclear)\b", q_low):
        if open_qs:
            q_list = "\n".join(
                f"- [{q.priority.upper()}] {q.simple_question_text if viewer_role != 'freelancer' else q.question_text}"
                for q in open_qs[:6]
            )
            sections.append(f"Open clarification decisions ({len(open_qs)}):\n{q_list}")
        else:
            sections.append("All recorded clarification questions have been answered.")

    if re.search(r"\b(?:progress|status|milestone|task|next|delivery|complete|done|blocked|blocker)\b", q_low):
        parts = [
            f"Execution progress is {progress_pct}% ({len(completed_tasks)}/{len(tasks)} applicable tasks completed).",
            f"Next milestone: {next_ms.title if next_ms else 'None scheduled yet'}.",
            f"Expected delivery: {project.expected_delivery or 'To be confirmed'}.",
        ]
        if blocked_tasks:
            parts.append("Blocked tasks: " + ", ".join(t.title for t in blocked_tasks) + ".")
        sections.append(" ".join(parts))

    if re.search(r"\b(?:change|modification|scope\s+change|extra|revision)\b", q_low):
        if changes:
            sections.append(
                f"Recorded scope change requests ({len(changes)}): "
                + "; ".join(f"'{c.request_text[:80]}' ({c.classification}, {c.status})" for c in changes[:4])
                + "."
            )
        else:
            sections.append("No scope change requests have been submitted yet.")

    # Dynamically pull matching requirements & top retrieved Hybrid RAG snippets for any specific topic query
    matched_reqs = [
        r for r in reqs
        if q_toks & {t for t in re.findall(r"[a-z0-9]+", f"{r.title} {r.description}".lower()) if len(t) >= 3}
    ]
    if matched_reqs:
        sections.append(
            "Relevant project requirements:\n"
            + "\n".join(f"- {r.req_code} [{r.status.upper()}]: {r.title} — {r.description[:140]}" for r in matched_reqs[:5])
        )

    if rag_hits and (not sections or len(sections) == 1):
        top_snippets = "\n".join(f"- [{h['record_type']}] {h['content'][:190]}" for h in rag_hits[:3])
        sections.append(f"Most relevant authorized project records:\n{top_snippets}")

    if re.search(r"\b(?:conflict|contradict|graph|briefdna|trace|source|lineage)\b", q_low):
        if unresolved_doc_conflicts:
            sections.append(
                f"Unresolved BriefDNA cross-document conflicts ({len(unresolved_doc_conflicts)}):\n"
                + "\n".join(
                    f"- [{c.conflict_type}] {c.explanation[:160]}"
                    for c in unresolved_doc_conflicts[:4]
                )
            )
        if graph_rag_ctx.get("graph_trace"):
            sections.append(
                "BriefDNA GraphRAG linked entities:\n"
                + "\n".join(
                    f"- {tr.get('from_label')} --[{tr.get('edge_type')}]--> {tr.get('to_label')}"
                    for tr in graph_rag_ctx["graph_trace"][:5]
                )
            )

    if re.search(r"\b(?:simulat|what\s+if|critical\s+path|cost\s+impact|timeline\s+impact|schedule\s+impact)\b", q_low):
        if latest_sims:
            sections.append(
                "Recent Scope Simulations:\n"
                + "\n".join(
                    f"- {s.title} [{s.status}]: effort delta={(s.calculation_json or {}).get('delta_effort_hours')}h, working days delta={(s.calculation_json or {}).get('delta_working_days')}d, cost delta={(s.calculation_json or {}).get('delta_cost')}"
                    for s in latest_sims
                )
            )
        else:
            sections.append("No what-if Scope Simulations have been saved for this project yet.")

    if re.search(r"\b(?:doneproof|verif|acceptance|criteria|deliverable\s+check|passed|failed)\b", q_low):
        if latest_vrun:
            sections.append(
                f"DoneProof verification ({criteria_count} acceptance criteria): latest run ({latest_vrun.browser_engine_used}) summary={latest_vrun.summary_json}."
            )
        else:
            sections.append(
                f"DoneProof has {criteria_count} acceptance criteria configured, and no verification run has been executed yet."
            )

    if not sections:
        sections.append(
            f"Project '{project.title}' is currently '{project.status.replace('_', ' ')}' with "
            f"{project.readiness_score}% requirement readiness and {progress_pct}% task completion "
            f"({len(confirmed)} confirmed requirements, {len(exclusions)} exclusions, {len(open_qs)} open questions, {len(changes)} change requests)."
        )

    return {
        "answer": "\n\n".join(sections),
        "provider_used": "deterministic_grounded_assistant",
        "model_used": "briefready-graphrag-memory-v7",
        "processing_mode": "deterministic_fallback",
        "used_fallback": True,
        "sources": sources,
        "graph_trace": graph_rag_ctx.get("graph_trace", []),
    }
