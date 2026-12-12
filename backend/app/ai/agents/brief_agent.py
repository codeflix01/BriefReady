"""Agent 9 — Brief Generation Agent.

Generates an editable structured project brief + clean copyable Markdown.
Enforces non-negotiable rules:
- Confirmed-only deliverables checklist (NO unconfirmed or AI-assumed items).
- Every unresolved field explicitly marked 'To be confirmed'.
- Clear provenance tags distinguishing customer-stated facts vs open items.
"""

from __future__ import annotations

import re
from typing import Optional

from app.schemas.contracts import (
    BriefSectionItem,
    ClarificationQuestionOut,
    ConflictOut,
    GeneratedBriefOut,
    MissingDecisionOut,
    RequirementOut,
)


_EXTRACTOR_PREFIX_RE = re.compile(
    r"^(?:Target timeline|Stated budget|Responsibility|Acceptance criterion|Revisions included)\s*:\s*",
    re.IGNORECASE,
)


def _format_req_value(r: RequirementOut) -> str:
    clean_title = _EXTRACTOR_PREFIX_RE.sub("", r.title).strip().rstrip(",.;:")
    quote = (r.source_quote or "").strip().rstrip(",.;:")
    if not quote or quote.lower() in clean_title.lower():
        return clean_title
    return f'{clean_title} (Source: "{quote}")'


def _join_or_tbc(items: list[RequirementOut]) -> str:
    if not items:
        return "To be confirmed"
    seen: list[str] = []
    for r in items:
        formatted = _format_req_value(r)
        if formatted and formatted not in seen:
            seen.append(formatted)
    return "; ".join(seen)


def generate_project_brief(
    project_title: Optional[str],
    project_category: str,
    requirements: list[RequirementOut],
    missing_decisions: list[MissingDecisionOut],
    clarification_questions: list[ClarificationQuestionOut],
    conflicts: list[ConflictOut],
    domain_dependencies: list[str] | None = None,
) -> GeneratedBriefOut:
    confirmed = [r for r in requirements if r.status == "confirmed"]
    unclear = [r for r in requirements if r.status == "unclear"]

    # Derive title cleanly from confirmed objective if not supplied
    if not project_title or not project_title.strip():
        obj = next((r.title for r in confirmed if r.category == "objectives"), None)
        cat_label = project_category.replace("_", " ").title()
        derived_title = f"{obj} — Project Brief" if obj else f"{cat_label} Project Brief"
    else:
        derived_title = project_title.strip()

    obj_items = [r for r in confirmed if r.category == "objectives"]
    if obj_items:
        project_objective = "; ".join(r.description for r in obj_items)
    elif confirmed:
        obj_titles = [_EXTRACTOR_PREFIX_RE.sub("", r.title).strip() for r in confirmed[:3]]
        project_objective = f"Deliver the customer-confirmed scope: {', '.join(obj_titles)}."
    else:
        project_objective = "To be confirmed"

    confirmed_scope = [
        BriefSectionItem(
            text=f"{_EXTRACTOR_PREFIX_RE.sub('', r.title).strip()}: {r.description}",
            provenance=r.provenance if r.provenance in {"customer_stated", "ai_suggestion", "freelancer_decision", "pending_approval"} else "customer_stated",  # type: ignore[arg-type]
            source_quote=r.source_quote,
        )
        for r in confirmed
        if r.requirement_type != "negative_constraint"
    ]

    confirmed_functional = [
        BriefSectionItem(
            text=f"{r.title} — {r.description}",
            provenance="customer_stated",
            source_quote=r.source_quote,
        )
        for r in confirmed
        if r.requirement_type in {"functional", "deliverable"}
    ]

    confirmed_non_functional = [
        BriefSectionItem(
            text=f"{r.title} — {r.description}",
            provenance="customer_stated",
            source_quote=r.source_quote,
        )
        for r in confirmed
        if r.requirement_type == "non_functional"
    ]

    # CONFIRMED-ONLY deliverables checklist (strictly excludes unclear, missing, AI assumptions, AND unresolved contradictions!)
    deliverables_checklist = [
        BriefSectionItem(
            text=_EXTRACTOR_PREFIX_RE.sub("", r.title).strip(),
            provenance="customer_stated",
            source_quote=r.source_quote,
        )
        for r in confirmed
        if r.requirement_type in {"deliverable", "functional", "non_functional"}
        and r.verification_label != "Conflicting"
    ]

    constraints = [
        BriefSectionItem(
            text=f"{_EXTRACTOR_PREFIX_RE.sub('', r.title).strip()}: {r.description}",
            provenance="customer_stated",
            source_quote=r.source_quote,
        )
        for r in confirmed
        if r.requirement_type in {"constraint", "negative_constraint"}
    ]

    design_confirmed = [r for r in confirmed if r.category == "design" or r.requirement_type == "design"]
    resp_confirmed = [
        r
        for r in confirmed
        if r.requirement_type == "responsibility"
        or r.category == "responsibilities"
        or r.title.lower().startswith("responsibility:")
        or any(
            k in f"{r.title} {r.description}".lower()
            for k in ("client provides", "client will provide", "customer provides", "customer supplies", "freelancer will handle", "freelancer handles", "content provision")
        )
    ]
    timeline_confirmed = [
        r
        for r in confirmed
        if r.category == "timeline"
        or r.requirement_type == "timeline"
        or r.title.lower().startswith(("target timeline:", "deadline:", "confirmed deadline:", "delivery timeline:"))
    ]
    budget_confirmed = [
        r
        for r in confirmed
        if r.category == "budget"
        or r.requirement_type == "budget"
        or r.title.lower().startswith(("stated budget:", "budget:", "confirmed budget:"))
    ]
    acceptance_confirmed = [
        r
        for r in confirmed
        if r.category == "acceptance"
        or any(
            k in f"{r.title} {r.description}".lower()
            for k in ("acceptance", "sign-off", "sign off", "signed off", "uat", "approval criteria")
        )
    ]

    design_str = _join_or_tbc(design_confirmed)
    resp_str = _join_or_tbc(resp_confirmed)
    deadline_str = _join_or_tbc(timeline_confirmed)
    budget_str = _join_or_tbc(budget_confirmed)
    acceptance_str = _join_or_tbc(acceptance_confirmed)

    open_decisions = [f"{m.title} — To be confirmed" for m in missing_decisions]
    for u in unclear:
        open_decisions.append(f"Clarify '{u.source_quote}' ({u.title}) — To be confirmed")
    for c in conflicts:
        open_decisions.insert(0, f"CONFLICT TO RESOLVE: {c.title} — {c.resolution_question}")

    q_texts = [f"[{q.priority.upper()}] {q.question}" for q in clarification_questions]
    deps = list(domain_dependencies or [])

    brief = GeneratedBriefOut(
        project_title=derived_title,
        project_objective=project_objective,
        confirmed_scope=confirmed_scope,
        confirmed_functional_requirements=confirmed_functional,
        confirmed_non_functional_requirements=confirmed_non_functional,
        deliverables_checklist=deliverables_checklist,
        design_preferences=design_str,
        constraints=constraints,
        responsibilities=resp_str,
        deadline=deadline_str,
        budget=budget_str,
        acceptance_criteria=acceptance_str,
        dependencies=deps,
        open_decisions=open_decisions,
        clarification_questions=q_texts,
    )
    brief.markdown = render_brief_markdown(brief)
    return brief


def render_brief_markdown(brief: GeneratedBriefOut) -> str:
    lines: list[str] = [
        f"# {brief.project_title}",
        "",
        "> **Scope Status:** Evidence-backed draft · Confirmed commitments only; unverified items remain marked *To be confirmed*.",
        "",
        "## 1. Project Objective",
        brief.project_objective,
        "",
        "## 2. Confirmed Deliverables Checklist (Evidence-Backed Only)",
    ]
    if brief.deliverables_checklist:
        for d in brief.deliverables_checklist:
            q_ref = f' — *(Source: "{d.source_quote}")*' if d.source_quote else ""
            lines.append(f"- [ ] {d.text}{q_ref}")
    else:
        lines.append("- To be confirmed (no concrete deliverables verified yet)")

    lines += ["", "## 3. Confirmed Functional Requirements"]
    if brief.confirmed_functional_requirements:
        for item in brief.confirmed_functional_requirements:
            lines.append(f"- {item.text}")
    else:
        lines.append("- To be confirmed")

    if brief.confirmed_non_functional_requirements:
        lines += ["", "## 4. Confirmed Non-Functional Requirements"]
        for item in brief.confirmed_non_functional_requirements:
            lines.append(f"- {item.text}")

    lines += ["", "## 5. Constraints & Explicit Exclusions"]
    if brief.constraints:
        for item in brief.constraints:
            lines.append(f"- {item.text}")
    else:
        lines.append("- None explicitly stated yet")

    lines += [
        "",
        "## 6. Key Project Parameters",
        f"- **Deadline:** {brief.deadline}",
        f"- **Budget:** {brief.budget}",
        f"- **Design Preferences:** {brief.design_preferences}",
        f"- **Responsibilities:** {brief.responsibilities}",
        f"- **Acceptance Criteria:** {brief.acceptance_criteria}",
        "",
        "## 7. Open Decisions (To Be Confirmed)",
    ]
    if brief.open_decisions:
        for od in brief.open_decisions:
            lines.append(f"- {od}")
    else:
        lines.append("- None remaining.")

    if brief.dependencies:
        lines += ["", "## Typical Dependencies (AI Guidance — Not Customer Commitments)"]
        for dep in brief.dependencies:
            lines.append(f"- {dep}")

    lines += ["", "## 8. Prioritised Clarification Questions"]
    if brief.clarification_questions:
        for idx, q in enumerate(brief.clarification_questions, start=1):
            lines.append(f"{idx}. {q}")
    else:
        lines.append("- No open clarification questions.")

    return "\n".join(lines)
