"""Agent 8 — V3 Context-Aware Deterministic Readiness Scoring Agent.

Transparent, auditable weighted scoring across 7 requirement dimensions:
- Project objectives: 15%
- Functional requirements: 25%
- Deliverables & acceptance criteria: 20%
- Constraints & responsibilities: 15%
- Timeline: 10%
- Budget: 10%
- Design preferences: 5%

V3 Improvements:
- Removes the V2 shortcut that awarded 100% to `design_preferences` when `total == 0`.
- Dynamically detects non-applicable dimensions (e.g., `design_preferences` is marked
  `not_applicable` with transparent weight renormalization for pure backend/API/hardware-sensor
  projects without visual UI scope).
- Tracks `previous_score`, `score_delta`, and `change_summary` after clarification answers.
Measures requirement completeness ONLY (never AI accuracy or probability of project success).
"""

from __future__ import annotations

import re
from typing import Any, Optional

from app.schemas.contracts import (
    ConflictOut,
    MissingDecisionOut,
    ReadinessCategoryScore,
    ReadinessOut,
    RequirementOut,
)

BASE_WEIGHTS: list[tuple[str, str, float]] = [
    ("project_objectives", "Project Objectives", 15.0),
    ("functional_requirements", "Functional Requirements", 25.0),
    ("deliverables_acceptance", "Deliverables & Acceptance Criteria", 20.0),
    ("constraints_responsibilities", "Constraints & Responsibilities", 15.0),
    ("timeline", "Timeline", 10.0),
    ("budget", "Budget", 10.0),
    ("design_preferences", "Design Preferences", 5.0),
]

CATEGORY_MAP = {
    "objectives": "project_objectives",
    "project_objectives": "project_objectives",
    "functional": "functional_requirements",
    "functional_requirements": "functional_requirements",
    "deliverables": "deliverables_acceptance",
    "deliverables_acceptance": "deliverables_acceptance",
    "constraints": "constraints_responsibilities",
    "constraints_responsibilities": "constraints_responsibilities",
    "timeline": "timeline",
    "budget": "budget",
    "design": "design_preferences",
    "design_preferences": "design_preferences",
}

NON_VISUAL_INDICATORS = re.compile(
    r"\b(?:rest\s+api|graphql\s+api|backend\s+only|headless|cli\s+tool|cron\s+job|etl\s+pipeline|data\s+migration|microservice|sdk|library|webhook\s+service)\b",
    re.IGNORECASE,
)
VISUAL_INDICATORS = re.compile(
    r"\b(?:website|ui|ux|design|logo|brand|figma|mobile\s+app|dashboard|portal|landing\s+page|poster|video|gallery|theme|layout|modern|premium|clean)\b",
    re.IGNORECASE,
)


def compute_readiness(
    requirements: list[RequirementOut],
    missing_decisions: list[MissingDecisionOut],
    conflicts: list[ConflictOut],
    not_applicable_dimensions: set[str] | None = None,
    request_text: str = "",
    previous_score: Optional[float] = None,
    resolved_decisions_count: int = 0,
    domain_profile: Optional[dict[str, Any]] = None,
) -> ReadinessOut:
    na_dims = set(not_applicable_dimensions or set())

    # Dynamically detect if design_preferences is genuinely not applicable (pure backend/CLI/API with no UI)
    if request_text and NON_VISUAL_INDICATORS.search(request_text) and not VISUAL_INDICATORS.search(request_text):
        na_dims.add("design_preferences")

    resolved_counts: dict[str, int] = {k: 0 for k, _, _ in BASE_WEIGHTS}
    unresolved_counts: dict[str, int] = {k: 0 for k, _, _ in BASE_WEIGHTS}

    for r in requirements:
        if r.status == "not_applicable":
            continue
        dim = CATEGORY_MAP.get(r.category, "functional_requirements")
        if r.status == "confirmed":
            resolved_counts[dim] += 1
        elif r.status in {"unclear", "missing"}:
            unresolved_counts[dim] += 1

    # If at least one confirmed functional/deliverable exists, objectives has a stated baseline
    if resolved_counts["project_objectives"] == 0 and (
        resolved_counts["functional_requirements"] > 0 or resolved_counts["deliverables_acceptance"] > 0
    ):
        resolved_counts["project_objectives"] = 1

    for m in missing_decisions:
        dim = CATEGORY_MAP.get(m.dimension, "functional_requirements")
        if dim not in na_dims and m.decision_state not in {"confirmed", "not_applicable", "deferred"}:
            unresolved_counts[dim] += 1

    # Applicable weight total for transparent renormalization
    applicable_weight_sum = sum(w for k, _, w in BASE_WEIGHTS if k not in na_dims)
    if applicable_weight_sum <= 0:
        applicable_weight_sum = 100.0

    cat_scores: list[ReadinessCategoryScore] = []
    total_score = 0.0
    score_reasons: list[str] = []
    improvement_actions: list[str] = []

    for dim_key, label, base_w in BASE_WEIGHTS:
        if dim_key in na_dims:
            cat_scores.append(
                ReadinessCategoryScore(
                    category=dim_key,
                    label=label,
                    weight=base_w,
                    effective_weight=0.0,
                    resolved=0,
                    total=0,
                    score=100.0,
                    applicable=False,
                )
            )
            score_reasons.append(f"{label}: marked not applicable for this project; weight renormalized across remaining dimensions.")
            continue

        eff_w = round((base_w / applicable_weight_sum) * 100.0, 2)
        res = resolved_counts[dim_key]
        unres = unresolved_counts[dim_key]
        total = res + unres

        # Honest V3 scoring: if a dimension is applicable and has 0 confirmed and 0 flagged missing,
        # do NOT fabricate 100% credit! For design_preferences only, if no visual issues were flagged
        # and no design preference was stated, score 50% (partial/neutral) unless explicitly confirmed or missing.
        if total == 0:
            if dim_key == "design_preferences":
                ratio = 0.5
            else:
                ratio = 0.0
        else:
            ratio = res / total

        dim_pct = round(ratio * 100.0, 1)
        total_score += eff_w * ratio

        cat_scores.append(
            ReadinessCategoryScore(
                category=dim_key,
                label=label,
                weight=base_w,
                effective_weight=eff_w,
                resolved=res,
                total=total,
                score=dim_pct,
                applicable=True,
            )
        )

        if dim_pct == 100.0 and total > 0:
            score_reasons.append(f"{label}: {res}/{total} decisions explicitly confirmed.")
        elif unres > 0:
            score_reasons.append(f"{label}: {res}/{total} resolved ({unres} open/unclear).")
            improvement_actions.append(
                f"Resolve {unres} open item(s) in {label} (+{round(eff_w * (1 - ratio), 1)} pts potential)."
            )
        elif total == 0 and dim_key != "design_preferences":
            score_reasons.append(f"{label}: not yet specified (0 confirmed decisions).")

    critical_unresolved: list[str] = [m.title for m in missing_decisions if m.is_critical]
    for conf in conflicts:
        critical_unresolved.insert(0, f"Conflict: {conf.title}")
    for r in requirements:
        if r.status == "unclear" and r.priority == "high":
            critical_unresolved.append(f"Unclear: {r.title}")

    conflict_penalty = sum(5.0 for c in conflicts if c.severity == "high")
    if conflict_penalty > 0:
        score_reasons.append(
            f"Deducted {int(conflict_penalty)} pts for {int(conflict_penalty // 5)} unresolved high-severity conflict(s)."
        )
        improvement_actions.insert(0, "Resolve detected requirement conflicts before approving the brief.")

    final_score = round(max(0.0, min(100.0, total_score - conflict_penalty)), 1)

    if final_score >= 85 and not critical_unresolved:
        readiness_label = "Ready for Scope Approval"
    elif final_score >= 60:
        readiness_label = "Partially Specified — Needs Key Decisions"
    elif final_score >= 30:
        readiness_label = "Early Draft — Significant Gaps Remaining"
    else:
        readiness_label = "Incomplete — High Misunderstanding Risk"

    score_delta: Optional[float] = None
    change_summary: list[str] = []
    if previous_score is not None:
        score_delta = round(final_score - previous_score, 1)
        if score_delta > 0:
            change_summary.append(
                f"Readiness increased by +{score_delta} pts (from {previous_score}% to {final_score}%) after incorporating {resolved_decisions_count} clarification answer(s)."
            )
        elif score_delta < 0:
            change_summary.append(
                f"Readiness adjusted by {score_delta} pts (from {previous_score}% to {final_score}%) because new clarification revealed open dependencies or conflicts."
            )
        else:
            change_summary.append(f"Readiness remained at {final_score}% after latest update.")

    return ReadinessOut(
        score=final_score,
        label=readiness_label,
        formula="Sum(effective_weight_i * (confirmed_i / total_applicable_i)) - 5 * high_severity_conflicts",
        categories=cat_scores,
        critical_unresolved=critical_unresolved,
        score_reasons=score_reasons,
        improvement_actions=improvement_actions[:6],
        previous_score=previous_score,
        score_delta=score_delta,
        change_summary=change_summary,
    )
