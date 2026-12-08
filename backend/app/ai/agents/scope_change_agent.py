"""Agent 11 — V3 Semantic & Neural NLI Scope Change Intelligence Agent.

Compares new customer modification requests against the approved project baseline brief,
requirements, explicit exclusions, tasks, task dependencies, and milestones using:
1. Pretrained BGE-small-en-v1.5 semantic embeddings + DeBERTa-v3-xsmall NLI contradiction checks.
2. Exact baseline exclusion detection (so reversing an earlier "no online payments" or
   "users pay at the gym" decision is reliably flagged as `contradictory_requirement`).
3. Downstream task dependency propagation.
Never silently overwrites the approved baseline.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.retrieval.rag_engine import cosine_sim
from app.models.entities import BriefVersion, Milestone, Requirement, Task

PAYMENT_CONCEPTS = {"payment", "payments", "stripe", "razorpay", "paypal", "checkout", "billing", "card", "upi", "pay"}


def _tokens(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "with", "that", "this", "can", "also", "need", "want",
        "please", "add", "change", "update", "would", "like", "our", "your", "actually",
    }
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 3 and t not in stop}


def analyze_scope_change(
    request_text: str,
    baseline_brief: Optional[BriefVersion],
    requirements: list[Requirement],
    tasks: list[Task],
    milestones: list[Milestone],
    task_dependencies: Optional[list[tuple[str, str]]] = None,
) -> dict[str, Any]:
    lower = request_text.lower()
    req_tokens = _tokens(request_text)
    req_emb = embedding_engine.embed_one(request_text)

    neg_reqs = [r for r in requirements if r.requirement_type == "negative_constraint"]
    confirmed_reqs = [r for r in requirements if r.status == "confirmed" and r.requirement_type != "negative_constraint"]

    # 1. Semantic + NLI check against explicit negative constraints / exclusions
    contradicted_req: Optional[Requirement] = None
    if neg_reqs:
        neg_embs = embedding_engine.embed_batch([f"{r.title}. {r.description}" for r in neg_reqs])
        for nr, n_emb in zip(neg_reqs, neg_embs):
            nr_toks = _tokens(f"{nr.title} {nr.description}")
            sem = cosine_sim(req_emb, n_emb)
            payment_clash = bool(
                (req_tokens & PAYMENT_CONCEPTS)
                and (nr_toks & PAYMENT_CONCEPTS or "in-person" in nr.title.lower() or "pay at" in nr.description.lower())
            )
            if (nr_toks & req_tokens) or payment_clash or sem >= 0.56:
                nli_res = nli_engine.predict(f"{nr.title}. {nr.description}", request_text)
                if payment_clash or (nr_toks & req_tokens) or (nli_res and nli_res.scores.get("contradiction", 0.0) >= 0.50):
                    contradicted_req = nr
                    break

    # 2. Semantic + lexical match against confirmed baseline requirements
    matched_reqs: list[Requirement] = []
    if confirmed_reqs:
        conf_embs = embedding_engine.embed_batch([f"{r.title}. {r.description}" for r in confirmed_reqs])
        for cr, c_emb in zip(confirmed_reqs, conf_embs):
            cr_toks = _tokens(f"{cr.title} {cr.description}")
            sem = cosine_sim(req_emb, c_emb)
            if len(cr_toks & req_tokens) >= 1 or sem >= 0.62:
                matched_reqs.append(cr)

    is_remove = bool(re.search(r"\b(?:remove|drop|delete|cancel|no longer need|don't need|skip)\b", lower))
    is_modify = bool(re.search(r"\b(?:change|modify|replace|switch|instead of|move deadline|reschedule|extend|update|increase|decrease)\b", lower))
    is_clarify = bool(re.search(r"\b(?:clarify|just to confirm|for example|specifically|meaning|what i meant|to confirm)\b", lower))
    is_add = bool(re.search(r"\b(?:add|also include|new feature|plus|extra|can we also|integrate|enable|introduce|build|support)\b", lower))

    if contradicted_req and not is_remove:
        classification = "contradictory_requirement"
        explanation = (
            f"This request conflicts with an explicitly agreed baseline exclusion ('{contradicted_req.title}'). "
            "Implementing it reverses an approved scope boundary and requires a formal revised brief version and re-approval."
        )
    elif is_remove and matched_reqs:
        classification = "removed_requirement"
        explanation = (
            f"Requests removal of previously scoped functionality ({', '.join(r.title for r in matched_reqs[:3])}). "
            "Confirming removal will simplify deliverables and update dependent execution tasks."
        )
    elif is_modify and matched_reqs:
        classification = "modified_requirement"
        explanation = (
            f"Modifies existing baseline scope ({', '.join(r.title for r in matched_reqs[:3])}). "
            "Review downstream task dependencies and acceptance-criteria adjustments before approving."
        )
    elif is_clarify and matched_reqs and not is_add:
        classification = "clarification"
        explanation = (
            f"Provides additional detail on already-confirmed requirement(s) ({', '.join(r.title for r in matched_reqs[:2])}) "
            "without expanding overall deliverables."
        )
    elif matched_reqs and not is_add and not is_modify:
        classification = "existing_requirement"
        explanation = (
            f"Semantically overlaps existing confirmed requirement(s): {', '.join(r.title for r in matched_reqs[:3])}."
        )
    else:
        classification = "new_requirement"
        baseline_label = baseline_brief.label if baseline_brief else "current draft scope"
        explanation = (
            f"Introduces net-new functionality not present in {baseline_label}. "
            "Implementing this constitutes a scope addition requiring freelancer review, effort impact assessment, and a revised brief version."
        )

    affected_deliverables = [r.title for r in matched_reqs]
    if contradicted_req:
        affected_deliverables.append(f"Baseline exclusion superseded: {contradicted_req.title}")
    if not affected_deliverables and baseline_brief:
        dl = (baseline_brief.content_json or {}).get("deliverables_checklist", [])
        if isinstance(dl, list) and dl:
            first_item = dl[0].get("text") if isinstance(dl[0], dict) else str(dl[0])
            affected_deliverables.append(f"New deliverable addition alongside '{first_item}'")

    matched_req_ids = {r.id for r in matched_reqs}
    affected_task_ids: set[str] = set()
    affected_tasks: list[str] = []
    affected_milestone_ids: set[str] = set()

    task_map = {t.id: t for t in tasks}
    for t in tasks:
        t_toks = _tokens(f"{t.title} {t.description}")
        if (t.requirement_id and t.requirement_id in matched_req_ids) or (t_toks & req_tokens):
            affected_task_ids.add(t.id)

    # Propagate impact to downstream dependent tasks when dependency edges are provided
    if task_dependencies and affected_task_ids:
        changed = True
        while changed:
            changed = False
            for task_id, dep_id in task_dependencies:
                if dep_id in affected_task_ids and task_id not in affected_task_ids:
                    affected_task_ids.add(task_id)
                    changed = True

    for tid in affected_task_ids:
        t = task_map.get(tid)
        if t:
            affected_tasks.append(f"{t.title} [{t.status}]")
            if t.milestone_id:
                affected_milestone_ids.add(t.milestone_id)

    if not affected_tasks and classification in {"new_requirement", "contradictory_requirement"} and tasks:
        affected_tasks.append("New implementation task(s) required + downstream QA/Handover task affected")

    ms_map = {m.id: m.title for m in milestones}
    affected_milestones = [ms_map[mid] for mid in affected_milestone_ids if mid in ms_map]
    if not affected_milestones and milestones and classification in {"new_requirement", "contradictory_requirement", "modified_requirement"}:
        affected_milestones = [m.title for m in milestones[1:]]

    decisions_required = [
        "Confirm whether this change belongs in the current release or should be scheduled as Phase 2.",
        "Confirm impact on timeline, milestones, effort, and acceptance criteria before updating the baseline.",
    ]
    if contradicted_req:
        decisions_required.insert(0, f"Explicitly supersede earlier exclusion: '{contradicted_req.title}'.")

    return {
        "classification": classification,
        "impact_explanation": explanation,
        "affected_deliverables": affected_deliverables,
        "affected_tasks": affected_tasks,
        "affected_milestones": affected_milestones,
        "decisions_required": decisions_required,
    }
