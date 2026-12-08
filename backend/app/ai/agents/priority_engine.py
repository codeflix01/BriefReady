"""V3 Dynamic Context-Aware Priority Engine.

Replaces hardcoded static `critical` booleans and blanket `priority="high"` defaults with
transparent, bounded, multi-factor impact scoring tailored to each specific project request.

Strictly separates:
- `customer_priority` (when customer explicitly stated urgency/must-have/optional)
- `ai_suggested_priority` (when customer did not explicitly state priority)
- `clarification_urgency` (priority of asking a clarification question based on rework,
  dependency, safety/compliance/privacy, timeline urgency, and scope impact)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Optional

PriorityLevel = Literal["high", "medium", "low"]
PrioritySource = Literal["customer_confirmed", "ai_suggested", "pending"]

# Explicit customer priority cues (never assumed unless stated in customer text)
CUSTOMER_HIGH_CUES = re.compile(
    r"\b(?:must[\s\-]have|critical|essential|mandatory|top\s+priority|high\s+priority|non[\s\-]negotiable|strictly\s+required|urgent|immediately|asap)\b",
    re.IGNORECASE,
)
CUSTOMER_LOW_CUES = re.compile(
    r"\b(?:nice[\s\-]to[\s\-]have|optional|if\s+possible|if\s+time\s+permits|if\s+budget\s+allows|phase\s*2|later|low\s+priority|bonus|maybe|might\s+need|could\s+also|eventually)\b",
    re.IGNORECASE,
)

# Risk / compliance / security / safety / financial impact signals (domain-agnostic)
HIGH_RISK_SIGNALS = re.compile(
    r"\b(?:patient|medical|health|hipaa|clinic|hospital|ehr|prescription|diagnosis|"
    r"payment|billing|checkout|stripe|razorpay|upi|bank|fintech|kyc|pci|transaction|"
    r"auth|login|password|rbac|role[\s\-]based|permission|privacy|gdpr|compliance|encryption|security|audit|"
    r"safety|alarm|alert|threshold|shutdown|industrial|sensor|telemetry|plc|scada|emergency|critical\s+failure)\b",
    re.IGNORECASE,
)

TIGHT_TIMELINE_SIGNALS = re.compile(
    r"\b(?:asap|urgent|tomorrow|this\s+week|next\s+(?:monday|tuesday|wednesday|thursday|friday)|"
    r"within\s+[1-7]\s+days?|in\s+[1-2]\s+weeks?|tight\s+deadline|hard\s+deadline|launch\s+event|wedding\s+date|expo|conference)\b",
    re.IGNORECASE,
)

FLEXIBLE_TIMELINE_SIGNALS = re.compile(
    r"\b(?:no\s+rush|flexible|whenever|take\s+your\s+time|next\s+quarter|few\s+months|no\s+strict\s+deadline)\b",
    re.IGNORECASE,
)

COSMETIC_OR_SECONDARY_SIGNALS = re.compile(
    r"\b(?:dark\s+mode|animation|color\s+palette|colour|font|favicon|footer|social\s+links|blog\s+comment|theme\s+toggle|aesthetic|polish|subtle)\b",
    re.IGNORECASE,
)

BLOCKING_DEPENDENCY_SIGNALS = re.compile(
    r"\b(?:conflict|contradict|schema|database|architecture|integration|api|webhook|protocol|hardware|sensor|"
    r"data\s+source|credentials|domain|dns|hosting|approval|workflow|booking|reservation|schedule|content|copy|photos|assets|deliverables|pages|screens|budget|deadline|launch\s+date)\b",
    re.IGNORECASE,
)


@dataclass
class PriorityAssessment:
    priority: PriorityLevel
    priority_source: PrioritySource
    score: float
    justification: str
    factors: dict[str, float]


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, round(v, 3)))


def _score_to_level(score: float) -> PriorityLevel:
    if score >= 0.66:
        return "high"
    if score >= 0.38:
        return "medium"
    return "low"


def score_requirement_priority(
    title: str,
    description: str,
    source_quote: Optional[str],
    category: str,
    requirement_type: str,
    status: str,
    full_request_text: str,
    customer_priority_hint: Optional[str] = None,
) -> PriorityAssessment:
    """Compute contextual priority for an extracted requirement with explicit justification."""
    combined_item = f"{title} {description} {source_quote or ''}"
    req_lower = full_request_text.lower()

    # 1. Check whether customer explicitly stated priority on this clause
    if customer_priority_hint in {"high", "medium", "low"}:
        lvl: PriorityLevel = customer_priority_hint  # type: ignore[assignment]
        score = 0.85 if lvl == "high" else (0.52 if lvl == "medium" else 0.25)
        return PriorityAssessment(
            priority=lvl,
            priority_source="customer_confirmed",
            score=score,
            justification=f"Customer explicitly indicated {lvl} priority in the request.",
            factors={"customer_explicit": score},
        )

    if CUSTOMER_LOW_CUES.search(combined_item):
        return PriorityAssessment(
            priority="low",
            priority_source="customer_confirmed",
            score=0.24,
            justification="Customer framed this as optional, conditional, or deferred (e.g., 'maybe', 'later', or 'Phase 2').",
            factors={"customer_optional": 0.24},
        )

    if CUSTOMER_HIGH_CUES.search(combined_item) and status == "confirmed":
        return PriorityAssessment(
            priority="high",
            priority_source="customer_confirmed",
            score=0.84,
            justification="Customer used explicit mandatory/urgency wording for this requirement.",
            factors={"customer_mandatory": 0.84},
        )

    # 2. AI-suggested contextual multi-factor scoring (6 normalized dimensions)
    has_risk = bool(HIGH_RISK_SIGNALS.search(combined_item))
    project_has_risk = bool(HIGH_RISK_SIGNALS.search(full_request_text))
    tight_time = bool(TIGHT_TIMELINE_SIGNALS.search(req_lower))
    flex_time = bool(FLEXIBLE_TIMELINE_SIGNALS.search(req_lower))
    is_cosmetic = bool(COSMETIC_OR_SECONDARY_SIGNALS.search(combined_item))
    is_blocking = bool(BLOCKING_DEPENDENCY_SIGNALS.search(combined_item))

    # Scope impact
    if requirement_type in {"negative_constraint", "deliverable"} or category == "objectives":
        scope_impact = 0.80
    elif requirement_type in {"functional", "timeline", "budget"}:
        scope_impact = 0.62 if not is_cosmetic else 0.30
    elif requirement_type in {"design", "non_functional"}:
        scope_impact = 0.35 if is_cosmetic else 0.50
    else:
        scope_impact = 0.45

    # Dependency impact
    if requirement_type in {"negative_constraint", "timeline", "budget"}:
        dep_impact = 0.78
    elif is_blocking:
        dep_impact = 0.68
    elif category == "design" or is_cosmetic:
        dep_impact = 0.28
    else:
        dep_impact = 0.45

    # Business importance
    if category == "objectives" or requirement_type == "deliverable":
        biz_imp = 0.82
    elif requirement_type == "negative_constraint":
        biz_imp = 0.76
    elif is_cosmetic:
        biz_imp = 0.28
    else:
        biz_imp = 0.55

    # Urgency
    if category == "timeline" and tight_time:
        urgency = 0.90
    elif tight_time:
        urgency = 0.65
    elif flex_time:
        urgency = 0.22
    else:
        urgency = 0.45

    # Risk / security / privacy / safety
    if has_risk:
        risk_score = 0.92
    elif project_has_risk and requirement_type in {"constraint", "negative_constraint", "responsibility"}:
        risk_score = 0.65
    else:
        risk_score = 0.20

    # Rework risk
    if status == "unclear" and (has_risk or is_blocking or category in {"timeline", "budget"}):
        rework_risk = 0.82
    elif status == "unclear":
        rework_risk = 0.55
    elif requirement_type == "negative_constraint":
        rework_risk = 0.75
    elif is_cosmetic:
        rework_risk = 0.25
    else:
        rework_risk = 0.45

    weighted = _clamp01(
        0.22 * scope_impact
        + 0.20 * dep_impact
        + 0.18 * biz_imp
        + 0.12 * urgency
        + 0.16 * risk_score
        + 0.12 * rework_risk
    )
    level = _score_to_level(weighted)

    reasons: list[str] = []
    if has_risk:
        reasons.append("touches privacy, security, financial, or operational safety scope")
    if requirement_type == "negative_constraint":
        reasons.append("explicit scope exclusion that prevents wasted engineering work")
    elif category == "objectives" or requirement_type == "deliverable":
        reasons.append("defines a primary project deliverable or objective")
    elif is_cosmetic:
        reasons.append("visual or secondary polish item with lower architectural dependency")
    if tight_time and category == "timeline":
        reasons.append("tight delivery constraint increases scheduling risk")
    elif flex_time and category == "timeline":
        reasons.append("timeline is stated as flexible")
    if is_blocking and not reasons:
        reasons.append("blocks downstream technical or workflow decisions")
    if not reasons:
        reasons.append("core functional/operational item with moderate downstream impact")

    justification = f"AI-suggested {level} priority (score {weighted:.2f}): " + "; ".join(reasons[:2]) + "."
    return PriorityAssessment(
        priority=level,
        priority_source="ai_suggested",
        score=weighted,
        justification=justification,
        factors={
            "scope_impact": scope_impact,
            "dependency_impact": dep_impact,
            "business_importance": biz_imp,
            "urgency": urgency,
            "risk_security_privacy": risk_score,
            "rework_risk": rework_risk,
        },
    )


def score_question_priority(
    question_text: str,
    reason: str,
    dimension: str,
    full_request_text: str,
    is_conflict: bool = False,
    related_req_count: int = 0,
    affected_deliverables_count: int = 0,
    domain_profile: Optional[dict[str, Any]] = None,
) -> PriorityAssessment:
    """Compute dynamic clarification urgency based on actual project context—never a static boolean."""
    q_comb = f"{question_text} {reason}"
    req_lower = full_request_text.lower()

    if is_conflict:
        return PriorityAssessment(
            priority="high",
            priority_source="ai_suggested",
            score=0.95,
            justification="High urgency (0.95): resolves a direct contradiction that blocks baseline scope approval.",
            factors={"conflict_blocker": 0.95},
        )

    has_risk = bool(HIGH_RISK_SIGNALS.search(q_comb))
    proj_risk = bool(HIGH_RISK_SIGNALS.search(full_request_text))
    tight_time = bool(TIGHT_TIMELINE_SIGNALS.search(req_lower))
    flex_time = bool(FLEXIBLE_TIMELINE_SIGNALS.search(req_lower))
    is_cosmetic = bool(COSMETIC_OR_SECONDARY_SIGNALS.search(q_comb)) or dimension == "design_preferences"
    is_blocking = bool(BLOCKING_DEPENDENCY_SIGNALS.search(q_comb))

    # Scope impact: questions affecting multiple deliverables or core workflow score higher
    scope_impact = 0.45 + min(0.40, 0.15 * max(related_req_count, affected_deliverables_count))
    if dimension in {"deliverables_acceptance", "functional_requirements"} and not is_cosmetic:
        scope_impact = max(scope_impact, 0.68)
    elif is_cosmetic:
        scope_impact = min(scope_impact, 0.35)

    # Dependency impact
    dep_impact = 0.72 if is_blocking else 0.40
    if dimension == "constraints_responsibilities" and re.search(r"\b(?:content|photos|assets|data|api|sensor|hardware|access|credentials)\b", q_comb, re.I):
        dep_impact = 0.82
    elif dimension == "design_preferences":
        dep_impact = 0.30

    # Urgency driven by actual project timeline signals
    if dimension == "timeline":
        urgency = 0.88 if tight_time else (0.30 if flex_time else 0.58)
    elif tight_time:
        urgency = 0.72
    elif flex_time:
        urgency = 0.22
    else:
        urgency = 0.45

    # Risk / compliance / security / privacy / financial
    if has_risk:
        risk_score = 0.92
    elif dimension == "budget" and not re.search(r"\b(?:flexible|open budget)\b", req_lower):
        risk_score = 0.60 if len(full_request_text) > 120 else 0.45
    elif proj_risk and dimension in {"constraints_responsibilities", "deliverables_acceptance"}:
        risk_score = 0.62
    else:
        risk_score = 0.22

    # Rework risk
    if has_risk or (is_blocking and tight_time):
        rework_risk = 0.85
    elif is_cosmetic:
        rework_risk = 0.32
    elif dimension in {"functional_requirements", "deliverables_acceptance"}:
        rework_risk = 0.65
    else:
        rework_risk = 0.48

    # Business importance
    biz_imp = 0.75 if (has_risk or dimension in {"project_objectives", "deliverables_acceptance"}) else (0.32 if is_cosmetic else 0.55)

    # Domain context modulation: e.g., for design/logo/video projects, visual direction has higher rework impact
    primary_cat = (domain_profile or {}).get("primary_category", "")
    if dimension == "design_preferences" and primary_cat in {"logo_design", "graphic_design", "ui_ux_design", "video_editing"}:
        scope_impact = max(scope_impact, 0.72)
        rework_risk = max(rework_risk, 0.75)
        biz_imp = max(biz_imp, 0.70)

    weighted = _clamp01(
        0.22 * scope_impact
        + 0.22 * dep_impact
        + 0.14 * biz_imp
        + 0.14 * urgency
        + 0.16 * risk_score
        + 0.12 * rework_risk
    )
    level = _score_to_level(weighted)

    why_parts: list[str] = []
    if has_risk:
        why_parts.append("involves security, privacy, compliance, payments, or operational safety")
    if tight_time and dimension == "timeline":
        why_parts.append("urgent/vague timeline creates immediate scheduling risk")
    elif flex_time and dimension == "timeline":
        why_parts.append("timeline appears flexible, lowering immediate urgency")
    if dimension == "design_preferences" and primary_cat in {"logo_design", "graphic_design", "ui_ux_design", "video_editing"}:
        why_parts.append("visual direction is central to this creative deliverable")
    elif is_cosmetic:
        why_parts.append("aesthetic preference can be refined after core scope is locked")
    if dep_impact >= 0.70 and not why_parts:
        why_parts.append("blocks downstream implementation or asset handoff")
    if scope_impact >= 0.68 and len(why_parts) < 2:
        why_parts.append("directly governs core deliverable boundaries")
    if not why_parts:
        why_parts.append("moderate impact on implementation clarity")

    justification = f"Dynamic {level} urgency (score {weighted:.2f}): " + "; ".join(why_parts[:2]) + "."
    return PriorityAssessment(
        priority=level,
        priority_source="ai_suggested",
        score=weighted,
        justification=justification,
        factors={
            "scope_impact": round(scope_impact, 3),
            "dependency_impact": round(dep_impact, 3),
            "business_importance": round(biz_imp, 3),
            "urgency": round(urgency, 3),
            "risk_security_privacy": round(risk_score, 3),
            "rework_risk": round(rework_risk, 3),
        },
    )
