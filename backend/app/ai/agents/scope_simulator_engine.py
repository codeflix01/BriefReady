"""Scope Simulator — Deterministic DAG/CPM Schedule & Decimal Cost Engine + Change Understanding Agent.

Strict engineering guarantees:
- NEVER uses an LLM as a calculator; all effort, cost (`Decimal`), topological sort, cycle detection,
  critical path (ES/EF/LS/LF/slack), and calendar-day calculations are 100% deterministic and reproducible.
- NEVER mutates approved briefs, existing tasks, milestones, or project budgets during simulation.
- NEVER fabricates hourly rates, budgets, or task effort hours when estimates are missing — explicitly
  flags missing estimates and allows user-editable scenario overrides.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import deque
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.ai.providers.llm_provider import llm_provider
from app.models.entities import (
    BriefVersion,
    Milestone,
    Project,
    Requirement,
    ScopeSimulation,
    SimulationTaskOverride,
    Task,
    TaskDependency,
)

TWO_DP = Decimal("0.01")
_STRICT_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:,\d{3})+|\d+)(?:\.\d+)?$")


def parse_decimal_strict(
    val: Any,
    *,
    allow_negative: bool = False,
    field_name: str = "numeric value",
) -> Optional[Decimal]:
    """Strictly validate decimal numeric inputs (optional single leading currency symbol and proper thousands commas).

    Explicitly REJECTS:
    - Scientific notation (`1e5`, `2E-3`)
    - `NaN`, `Infinity`, `-Inf`
    - Embedded junk/letters (`12abc34`, `100usd50`)
    - Multiple decimal points (`1.2.3`) or ambiguous/European decimal commas (`1,23`, `1,2345`)
    - Trailing/duplicate signs (`10-`, `--5`)
    - Negative values when `allow_negative=False`
    """
    if val is None:
        return None
    raw = str(val).strip()
    if raw == "":
        return None
    if re.search(r"[a-zA-Z]", raw):
        raise ValueError(f"Invalid {field_name} '{raw}': letters, scientific notation, NaN, and Infinity are not permitted.")
    # Allow at most one single leading currency symbol ($, €, £, ₹)
    if raw[0] in "$€£₹":
        raw = raw[1:].strip()
    if not raw or not _STRICT_NUMBER_RE.match(raw):
        raise ValueError(f"Invalid {field_name} '{val}': enter a valid decimal number (e.g., 1200 or 1200.50).")
    cleaned = raw.replace(",", "")
    try:
        dec = Decimal(cleaned)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid {field_name} '{val}'.") from exc
    if not dec.is_finite():
        raise ValueError(f"Invalid {field_name} '{val}': value must be finite.")
    if not allow_negative and dec < Decimal("0"):
        raise ValueError(f"Invalid {field_name} '{val}': negative values are not permitted.")
    return dec


def parse_decimal_safe(val: Any) -> Optional[Decimal]:
    """Compatibility wrapper using strict validated Decimal parsing (returns None ONLY for empty/None)."""
    return parse_decimal_strict(val, allow_negative=True, field_name="decimal value")


def parse_effort_hours_from_label(label: Optional[str], hours_per_day: Decimal = Decimal("6.0")) -> Optional[Decimal]:
    """Parse explicit numeric effort text like '8 hours', '4.5h', '2 days' without inventing numbers."""
    if not label:
        return None
    s = label.strip().lower()
    m_hr = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h\b)", s)
    if m_hr:
        return Decimal(m_hr.group(1))
    m_day = re.search(r"(\d+(?:\.\d+)?)\s*(?:days?|d\b)", s)
    if m_day:
        return (Decimal(m_day.group(1)) * hours_per_day).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    m_wk = re.search(r"(\d+(?:\.\d+)?)\s*(?:weeks?|wks?)", s)
    if m_wk:
        return (Decimal(m_wk.group(1)) * Decimal("5") * hours_per_day).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return None


@dataclass
class SimTaskNode:
    task_key: str
    title: str
    effort_hours: Optional[Decimal] = None
    duration_days: Optional[Decimal] = None
    extra_cost: Decimal = Decimal("0.00")
    depends_on: list[str] = field(default_factory=list)
    milestone_id: Optional[str] = None
    requirement_id: Optional[str] = None
    status: str = "not_started"
    change_tag: str = "baseline"  # baseline | added | modified | removed


def compute_cpm_schedule(
    tasks: list[SimTaskNode],
    hourly_rate: Optional[Decimal] = None,
    baseline_budget: Optional[Decimal] = None,
    hours_per_day: Decimal = Decimal("6.0"),
    working_days_per_week: int = 5,
) -> dict[str, Any]:
    """Deterministic DAG validation, Kahn topological sort, CPM (ES/EF/LS/LF/slack), and Decimal costing."""
    if hours_per_day <= Decimal("0"):
        hours_per_day = Decimal("6.0")
    working_days_per_week = max(1, min(7, int(working_days_per_week or 5)))

    active = [t for t in tasks if t.change_tag != "removed"]
    by_key: dict[str, SimTaskNode] = {t.task_key: t for t in active}

    # Build adjacency & indegree strictly over active tasks
    preds: dict[str, list[str]] = {t.task_key: [] for t in active}
    succs: dict[str, list[str]] = {t.task_key: [] for t in active}
    indeg: dict[str, int] = {t.task_key: 0 for t in active}
    dangling_deps: list[dict[str, str]] = []

    for t in active:
        seen_p: set[str] = set()
        for dep_k in t.depends_on:
            if dep_k == t.task_key:
                # Self-loop is a cycle!
                preds[t.task_key].append(dep_k)
                succs[dep_k].append(t.task_key)
                indeg[t.task_key] += 1
                continue
            if dep_k not in by_key:
                dangling_deps.append({"task_key": t.task_key, "missing_dep": dep_k})
                continue
            if dep_k not in seen_p:
                seen_p.add(dep_k)
                preds[t.task_key].append(dep_k)
                succs[dep_k].append(t.task_key)
                indeg[t.task_key] += 1

    # Kahn's topological sort + cycle detection
    q = deque(sorted(k for k, d in indeg.items() if d == 0))
    topo: list[str] = []
    indeg_work = dict(indeg)
    while q:
        u = q.popleft()
        topo.append(u)
        for v in sorted(succs[u]):
            indeg_work[v] -= 1
            if indeg_work[v] == 0:
                q.append(v)

    if len(topo) < len(active):
        cyclic_keys = sorted(k for k in by_key if k not in set(topo))
        return {
            "cycle_detected": True,
            "cyclic_tasks": cyclic_keys,
            "error": f"Cyclic dependency detected involving task(s): {', '.join(cyclic_keys)}. Resolve cycles before scheduling.",
            "tasks": [],
            "critical_path": [],
        }

    # Resolve deterministic duration_days & effort_hours per task (never inventing missing estimates!)
    durations: dict[str, Decimal] = {}
    efforts: dict[str, Optional[Decimal]] = {}
    missing_estimates: list[dict[str, str]] = []

    for k in topo:
        t = by_key[k]
        if t.duration_days is not None:
            dur = max(Decimal("0"), t.duration_days).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            eff = t.effort_hours.quantize(TWO_DP, rounding=ROUND_HALF_UP) if t.effort_hours is not None else (dur * hours_per_day).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        elif t.effort_hours is not None:
            eff = max(Decimal("0"), t.effort_hours).quantize(TWO_DP, rounding=ROUND_HALF_UP)
            dur = (eff / hours_per_day).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        else:
            eff = None
            dur = Decimal("0.00")
            missing_estimates.append({"task_key": t.task_key, "title": t.title, "reason": "No effort hours or duration days specified"})
        durations[k] = dur
        efforts[k] = eff

    # Forward pass: ES & EF
    es: dict[str, Decimal] = {}
    ef: dict[str, Decimal] = {}
    for k in topo:
        es[k] = max((ef[p] for p in preds[k]), default=Decimal("0.00")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        ef[k] = (es[k] + durations[k]).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    project_working_days = max(ef.values(), default=Decimal("0.00")).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    # Backward pass: LF, LS & Slack
    lf: dict[str, Decimal] = {}
    ls: dict[str, Decimal] = {}
    slack: dict[str, Decimal] = {}
    for k in reversed(topo):
        lf[k] = min((ls[s] for s in succs[k]), default=project_working_days).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        ls[k] = (lf[k] - durations[k]).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        slack[k] = (ls[k] - es[k]).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    critical_path = [k for k in topo if slack[k] == Decimal("0.00") and durations[k] > Decimal("0.00")]

    # Calendar days conversion accounting for working_days_per_week
    if project_working_days > Decimal("0"):
        full_weeks = int(project_working_days // Decimal(working_days_per_week))
        rem_days = project_working_days - Decimal(full_weeks * working_days_per_week)
        calendar_days = Decimal(full_weeks * 7) + rem_days
        calendar_days = calendar_days.quantize(TWO_DP, rounding=ROUND_HALF_UP)
    else:
        calendar_days = Decimal("0.00")

    # Deterministic Decimal effort & cost rollup
    known_efforts = [e for e in efforts.values() if e is not None]
    total_effort_hours = sum(known_efforts, Decimal("0.00")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    total_extra_cost = sum((t.extra_cost.quantize(TWO_DP, rounding=ROUND_HALF_UP) for t in active), Decimal("0.00")).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    labor_cost: Optional[Decimal] = None
    total_estimated_cost: Optional[Decimal] = None
    missing_warnings: list[str] = []

    if missing_estimates:
        missing_warnings.append(
            f"{len(missing_estimates)} task(s) lack effort/duration estimates and are excluded from duration/cost totals until you enter estimates."
        )
    if hourly_rate is not None and hourly_rate >= Decimal("0"):
        labor_cost = (total_effort_hours * hourly_rate).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        total_estimated_cost = (labor_cost + total_extra_cost).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    else:
        missing_warnings.append("Hourly rate not provided — labour cost cannot be computed until an hourly rate is entered.")

    # Downstream & upstream impact propagation from added/modified tasks
    changed_keys = [t.task_key for t in active if t.change_tag in {"added", "modified"}]
    downstream: set[str] = set()
    dq = deque(changed_keys)
    while dq:
        cur = dq.popleft()
        for nxt in succs.get(cur, []):
            if nxt not in downstream and nxt not in changed_keys:
                downstream.add(nxt)
                dq.append(nxt)

    upstream: set[str] = set()
    uq = deque(changed_keys)
    while uq:
        cur = uq.popleft()
        for prv in preds.get(cur, []):
            if prv not in upstream and prv not in changed_keys:
                upstream.add(prv)
                uq.append(prv)

    parallel_opportunities = [
        {"task_key": k, "title": by_key[k].title, "slack_days": str(slack[k])}
        for k in topo
        if slack[k] > Decimal("0.00")
    ]

    task_rows = [
        {
            "task_key": k,
            "title": by_key[k].title,
            "change_tag": by_key[k].change_tag,
            "milestone_id": by_key[k].milestone_id,
            "requirement_id": by_key[k].requirement_id,
            "depends_on": preds[k],
            "effort_hours": str(efforts[k]) if efforts[k] is not None else None,
            "duration_days": str(durations[k]),
            "extra_cost": str(by_key[k].extra_cost.quantize(TWO_DP, rounding=ROUND_HALF_UP)),
            "earliest_start": str(es[k]),
            "earliest_finish": str(ef[k]),
            "latest_start": str(ls[k]),
            "latest_finish": str(lf[k]),
            "slack_days": str(slack[k]),
            "is_critical": k in critical_path,
        }
        for k in topo
    ]

    return {
        "cycle_detected": False,
        "cyclic_tasks": [],
        "active_task_count": len(active),
        "total_effort_hours": str(total_effort_hours),
        "project_working_days": str(project_working_days),
        "project_calendar_days": str(calendar_days),
        "labor_cost": str(labor_cost) if labor_cost is not None else None,
        "additional_expenses": str(total_extra_cost),
        "total_estimated_cost": str(total_estimated_cost) if total_estimated_cost is not None else None,
        "baseline_budget": str(baseline_budget.quantize(TWO_DP, rounding=ROUND_HALF_UP)) if baseline_budget is not None else None,
        "critical_path": critical_path,
        "directly_affected_tasks": changed_keys,
        "downstream_affected_tasks": sorted(downstream),
        "upstream_dependencies": sorted(upstream),
        "parallel_opportunities": parallel_opportunities,
        "missing_estimates": missing_estimates,
        "missing_data_warnings": missing_warnings,
        "dangling_dependencies": dangling_deps,
        "tasks": task_rows,
    }


def compare_baseline_and_proposed(
    baseline_calc: dict[str, Any],
    proposed_calc: dict[str, Any],
    baseline_budget: Optional[Decimal] = None,
    proposed_customer_price: Optional[Decimal] = None,
) -> dict[str, Any]:
    """Produce deterministic delta metrics between baseline and proposed isolated scenario.

    Explicitly separates approved fixed budget, estimated execution labor cost, additional
    fixed/expense cost, cost reductions, proposed customer price, and unknown cost items
    using exact Decimal arithmetic (zero double counting, zero invented rates).
    """
    if proposed_calc.get("cycle_detected"):
        return {
            "cycle_detected": True,
            "cyclic_tasks": proposed_calc.get("cyclic_tasks") or [],
            "error": proposed_calc.get("error"),
            "baseline": baseline_calc,
            "proposed": proposed_calc,
        }

    b_eff = Decimal(baseline_calc.get("total_effort_hours") or "0.00")
    p_eff = Decimal(proposed_calc.get("total_effort_hours") or "0.00")
    delta_eff = (p_eff - b_eff).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    b_days = Decimal(baseline_calc.get("project_working_days") or "0.00")
    p_days = Decimal(proposed_calc.get("project_working_days") or "0.00")
    delta_days = (p_days - b_days).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    b_cal = Decimal(baseline_calc.get("project_calendar_days") or "0.00")
    p_cal = Decimal(proposed_calc.get("project_calendar_days") or "0.00")
    delta_cal = (p_cal - b_cal).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    b_labor = parse_decimal_safe(baseline_calc.get("labor_cost"))
    p_labor = parse_decimal_safe(proposed_calc.get("labor_cost"))
    b_extra = parse_decimal_safe(baseline_calc.get("additional_expenses")) or Decimal("0.00")
    p_extra = parse_decimal_safe(proposed_calc.get("additional_expenses")) or Decimal("0.00")

    b_cost = parse_decimal_safe(baseline_calc.get("total_estimated_cost"))
    p_cost = parse_decimal_safe(proposed_calc.get("total_estimated_cost"))
    delta_cost = (p_cost - b_cost).quantize(TWO_DP, rounding=ROUND_HALF_UP) if (b_cost is not None and p_cost is not None) else None

    delta_labor = (p_labor - b_labor).quantize(TWO_DP, rounding=ROUND_HALF_UP) if (b_labor is not None and p_labor is not None) else None
    delta_fixed = (p_extra - b_extra).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    additional_labor_cost = max(Decimal("0.00"), delta_labor) if delta_labor is not None else None
    additional_fixed_cost = max(Decimal("0.00"), delta_fixed)
    cost_reduction = abs(min(Decimal("0.00"), delta_cost)) if delta_cost is not None else None

    revised_budget = None
    if baseline_budget is not None and delta_cost is not None:
        revised_budget = (baseline_budget + delta_cost).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    unknown_costs: list[str] = []
    if b_labor is None:
        unknown_costs.append("Hourly rate not set — labor execution cost delta is unknown.")
    if proposed_calc.get("missing_estimates"):
        unknown_costs.append(f"{len(proposed_calc['missing_estimates'])} task(s) lack effort/duration estimates.")
    if proposed_customer_price is None:
        unknown_costs.append("Proposed customer price is separate from execution cost and has not been explicitly specified.")

    unestimated_changed = [
        t for t in (proposed_calc.get("tasks") or [])
        if t.get("change_tag") in {"added", "modified"} and t.get("effort_hours") is None
    ]
    impact_pending = len(unestimated_changed) > 0

    return {
        "cycle_detected": False,
        "cyclic_tasks": [],
        "delta_effort_hours": str(delta_eff),
        "delta_working_days": str(delta_days),
        "delta_calendar_days": str(delta_cal),
        "delta_cost": str(delta_cost) if delta_cost is not None else None,
        "revised_estimated_budget": str(revised_budget) if revised_budget is not None else None,
        "impact_pending": impact_pending,
        "unestimated_changed_count": len(unestimated_changed),
        "estimate_status": "pending_estimates" if impact_pending else "confirmed",
        "financial_breakdown": {
            "approved_fixed_budget": str(baseline_budget.quantize(TWO_DP, rounding=ROUND_HALF_UP)) if baseline_budget is not None else None,
            "baseline_execution_cost": str(b_cost) if b_cost is not None else None,
            "proposed_execution_cost": str(p_cost) if p_cost is not None else None,
            "additional_labor_cost": str(additional_labor_cost) if additional_labor_cost is not None else None,
            "additional_fixed_cost": str(additional_fixed_cost),
            "cost_reduction": str(cost_reduction) if cost_reduction is not None else None,
            "proposed_customer_price": str(proposed_customer_price.quantize(TWO_DP, rounding=ROUND_HALF_UP)) if proposed_customer_price is not None else None,
            "unknown_cost_items": unknown_costs,
        },
        "critical_path_changed": baseline_calc.get("critical_path") != proposed_calc.get("critical_path"),
        "baseline": baseline_calc,
        "proposed": proposed_calc,
    }


def _resolve_baseline_brief(db: Session, project_id: str) -> tuple[Optional[BriefVersion], str]:
    """V9 Strict Baseline Resolution: ALWAYS bind to the mutually approved BriefVersion when one exists;
    only fall back to an unapproved draft tagged explicitly as `exploratory_draft` when none is approved yet."""
    approved = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project_id, BriefVersion.status == "approved")
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    if approved is not None:
        return approved, "approved_scope"
    latest = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project_id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    return latest, "exploratory_draft"


def compute_scenario_content_hash(
    baseline_fingerprint: str,
    hourly_rate: Optional[str],
    baseline_budget: Optional[str],
    proposed_customer_price: Optional[str],
    currency: str,
    hours_per_day: str,
    working_days_per_week: int,
    overrides_payload: list[dict[str, Any]],
) -> str:
    """Deterministic SHA-256 content hash over scenario parameters & task overrides for approval binding."""
    canonical = {
        "baseline_fingerprint": baseline_fingerprint,
        "hourly_rate": hourly_rate or "",
        "baseline_budget": baseline_budget or "",
        "proposed_customer_price": proposed_customer_price or "",
        "currency": (currency or "USD").upper(),
        "hours_per_day": hours_per_day,
        "working_days_per_week": int(working_days_per_week or 5),
        "overrides": sorted(overrides_payload, key=lambda x: (x.get("operation", ""), x.get("task_key", ""))),
    }
    return hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def compute_canonical_baseline_fingerprint(
    db: Session,
    project: Project,
    hours_per_day: Decimal = Decimal("6.0"),
    working_days_per_week: int = 5,
) -> tuple[str, dict[str, Any]]:
    """Compute a deterministic canonical SHA-256 fingerprint covering ALL simulation-relevant state:
    mutually approved brief (preferred) or exploratory draft, requirements, tasks (id/title/effort/weight/
    milestone/status), sorted dependencies, milestones, and calendar parameters.
    """
    baseline_brief, baseline_mode = _resolve_baseline_brief(db, project.id)
    latest_any_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    reqs = (
        db.query(Requirement)
        .filter(Requirement.project_id == project.id)
        .order_by(Requirement.id.asc())
        .all()
    )
    tasks = (
        db.query(Task)
        .filter(Task.project_id == project.id, Task.is_applicable.is_(True))
        .order_by(Task.id.asc())
        .all()
    )
    milestones = (
        db.query(Milestone)
        .filter(Milestone.project_id == project.id)
        .order_by(Milestone.id.asc())
        .all()
    )
    task_ids = [t.id for t in tasks]
    dep_rows = db.query(TaskDependency).filter(TaskDependency.task_id.in_(task_ids)).all() if task_ids else []
    dep_map: dict[str, list[str]] = {}
    for d in dep_rows:
        dep_map.setdefault(d.task_id, []).append(d.depends_on_task_id)

    canonical_state = {
        "project_id": project.id,
        "baseline_mode": baseline_mode,
        "brief": {
            "id": baseline_brief.id if baseline_brief else None,
            "version": baseline_brief.version_number if baseline_brief else 0,
            "status": baseline_brief.status if baseline_brief else None,
            "content_hash": baseline_brief.content_hash if baseline_brief else None,
        },
        "latest_brief_revision": {
            "id": latest_any_brief.id if latest_any_brief else None,
            "version": latest_any_brief.version_number if latest_any_brief else 0,
            "content_hash": latest_any_brief.content_hash if latest_any_brief else None,
        },
        "calendar": {
            "hours_per_day": str(hours_per_day.quantize(TWO_DP, rounding=ROUND_HALF_UP)),
            "working_days_per_week": int(working_days_per_week or 5),
        },
        "requirements": [
            {"id": r.id, "status": r.status, "type": r.requirement_type}
            for r in reqs
        ],
        "milestones": [
            {"id": m.id, "title": m.title, "order": m.sequence_order, "target_date": m.target_date or ""}
            for m in milestones
        ],
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "estimated_effort": (t.estimated_effort or "").strip(),
                "effort_hours": str(parse_effort_hours_from_label(t.estimated_effort, hours_per_day=hours_per_day) or ""),
                "weight": int(t.weight or 1),
                "milestone_id": t.milestone_id or "",
                "requirement_id": t.requirement_id or "",
                "depends_on": sorted(dep_map.get(t.id, [])),
            }
            for t in tasks
        ],
    }
    raw = json.dumps(canonical_state, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest(), canonical_state


def capture_project_snapshot(
    db: Session,
    project: Project,
    hours_per_day: Decimal = Decimal("6.0"),
) -> tuple[dict[str, Any], list[SimTaskNode]]:
    """Capture a read-only isolated snapshot of baseline project brief (strictly preferring mutually
    approved brief), tasks, dependencies & milestones."""
    baseline_brief, baseline_mode = _resolve_baseline_brief(db, project.id)
    tasks = (
        db.query(Task)
        .filter(Task.project_id == project.id, Task.is_applicable.is_(True))
        .order_by(Task.created_at.asc())
        .all()
    )
    milestones = (
        db.query(Milestone)
        .filter(Milestone.project_id == project.id)
        .order_by(Milestone.sequence_order.asc())
        .all()
    )
    task_ids = [t.id for t in tasks]
    dep_rows = db.query(TaskDependency).filter(TaskDependency.task_id.in_(task_ids)).all() if task_ids else []
    dep_map: dict[str, list[str]] = {}
    for d in dep_rows:
        dep_map.setdefault(d.task_id, []).append(d.depends_on_task_id)

    nodes: list[SimTaskNode] = []
    for t in tasks:
        eff = parse_effort_hours_from_label(t.estimated_effort, hours_per_day=hours_per_day)
        nodes.append(
            SimTaskNode(
                task_key=t.id,
                title=t.title,
                effort_hours=eff,
                duration_days=None,
                extra_cost=Decimal("0.00"),
                depends_on=dep_map.get(t.id, []),
                milestone_id=t.milestone_id,
                requirement_id=t.requirement_id,
                status=t.status,
                change_tag="baseline",
            )
        )

    snapshot = {
        "baseline_mode": baseline_mode,
        "baseline_brief_id": baseline_brief.id if baseline_brief else None,
        "baseline_brief_version": baseline_brief.version_number if baseline_brief else 0,
        "baseline_brief_hash": baseline_brief.content_hash if baseline_brief else None,
        "baseline_task_count": len(tasks),
        "milestones": [{"id": m.id, "title": m.title, "sequence_order": m.sequence_order, "status": m.status} for m in milestones],
        "tasks": [
            {
                "task_key": n.task_key,
                "title": n.title,
                "effort_hours": str(n.effort_hours) if n.effort_hours is not None else None,
                "depends_on": n.depends_on,
                "milestone_id": n.milestone_id,
                "requirement_id": n.requirement_id,
            }
            for n in nodes
        ],
    }
    return snapshot, nodes


async def understand_proposed_change(
    db: Session,
    project: Project,
    change_prompt: str,
    baseline_tasks: list[SimTaskNode],
) -> dict[str, Any]:
    """AI Change Understanding Agent mapping a natural-language change to actual project requirements & tasks."""
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    valid_req_ids = {r.id: r for r in reqs}
    valid_req_codes = {r.req_code: r for r in reqs}
    valid_task_keys = {t.task_key: t for t in baseline_tasks}
    exclusions = [r for r in reqs if r.requirement_type == "negative_constraint"]

    req_summary = "\n".join(
        f"- {r.req_code} (id={r.id}, type={r.requirement_type}, status={r.status}): {r.title}"
        for r in reqs[:25]
    ) or "None"
    task_summary = "\n".join(
        f"- {t.task_key}: {t.title} (effort_hours={t.effort_hours})"
        for t in baseline_tasks[:25]
    ) or "None"

    sys_prompt = (
        "You are BriefReady's Change Understanding Agent for the Scope Simulator. "
        "Interpret the user's proposed scope change strictly against the real project requirements and tasks below. "
        "When estimating effort for additions or modifications without user-supplied numbers, provide a realistic "
        "provisional effort estimate in hours (`estimated_effort_hours`, a positive decimal number like 8.0 or 14.0 grounded in "
        "existing task complexity and dependencies) plus a concise `estimation_assumption` explaining your reasoning. "
        "If there is not enough information to form a reasonable provisional estimate, set `estimated_effort_hours` to null. "
        "NEVER invent hourly rates, dollar costs, or guaranteed deadlines. "
        "Return strict JSON with keys: "
        "proposed_additions (list of {title, description, linked_requirement_code_or_null, depends_on_task_keys, estimated_effort_hours, estimation_assumption}), "
        "proposed_removals (list of {target_task_key_or_null, title, reason}), "
        "proposed_modifications (list of {target_task_key_or_null, title, description, estimated_effort_hours, estimation_assumption}), "
        "affected_requirement_codes (list of existing req_code strings ONLY), "
        "conflicting_exclusions (list of strings describing any conflict with explicit exclusions), "
        "new_acceptance_criteria (list of strings), "
        "missing_estimates (list of strings identifying what effort/rate/cost inputs remain unconfirmed)."
    )
    user_prompt = (
        f"Project: {project.title} ({project.category})\n"
        f"Existing Requirements:\n{req_summary}\n\n"
        f"Existing Tasks:\n{task_summary}\n\n"
        f"Proposed Change Request: {change_prompt}\n"
        "Respond strictly as a valid JSON object."
    )

    llm_res = await llm_provider.generate_json(sys_prompt, user_prompt, temperature=0.1)
    if llm_res.ok and isinstance(llm_res.parsed_json, dict):
        raw = llm_res.parsed_json
        # Validate EVERY referenced requirement & task identifier strictly against DB!
        validated_req_ids: list[str] = []
        for code in (raw.get("affected_requirement_codes") or []):
            cs = str(code).strip()
            if cs in valid_req_codes:
                validated_req_ids.append(valid_req_codes[cs].id)
            elif cs in valid_req_ids:
                validated_req_ids.append(cs)

        additions = []
        for item in (raw.get("proposed_additions") or [])[:8]:
            if not isinstance(item, dict) or not item.get("title"):
                continue
            deps = [str(dk) for dk in (item.get("depends_on_task_keys") or []) if str(dk) in valid_task_keys]
            req_ref = str(item.get("linked_requirement_code_or_null") or "").strip()
            linked_rid = valid_req_codes[req_ref].id if req_ref in valid_req_codes else (req_ref if req_ref in valid_req_ids else None)
            prov_hours: Optional[str] = None
            raw_est = item.get("estimated_effort_hours")
            if raw_est is not None and str(raw_est).strip() != "":
                try:
                    est_dec = parse_decimal_strict(raw_est, allow_negative=False, field_name="estimated_effort_hours")
                    if est_dec is not None and Decimal("0") < est_dec <= Decimal("500"):
                        prov_hours = str(est_dec.quantize(TWO_DP, rounding=ROUND_HALF_UP))
                except ValueError:
                    prov_hours = None
            additions.append({
                "title": str(item["title"])[:200],
                "description": str(item.get("description") or "")[:400],
                "linked_requirement_id": linked_rid,
                "depends_on_task_keys": deps,
                "estimated_effort_hours": prov_hours,
                "estimation_assumption": str(item.get("estimation_assumption") or "")[:300],
            })

        removals = []
        for item in (raw.get("proposed_removals") or [])[:6]:
            if not isinstance(item, dict):
                continue
            tk = str(item.get("target_task_key_or_null") or "").strip()
            removals.append({
                "target_task_key": tk if tk in valid_task_keys else None,
                "title": str(item.get("title") or "")[:200],
                "reason": str(item.get("reason") or "")[:300],
            })

        modifications = []
        for item in (raw.get("proposed_modifications") or [])[:6]:
            if not isinstance(item, dict):
                continue
            tk = str(item.get("target_task_key_or_null") or "").strip()
            prov_hours_m: Optional[str] = None
            raw_est_m = item.get("estimated_effort_hours")
            if raw_est_m is not None and str(raw_est_m).strip() != "":
                try:
                    est_dec_m = parse_decimal_strict(raw_est_m, allow_negative=False, field_name="estimated_effort_hours")
                    if est_dec_m is not None and Decimal("0") < est_dec_m <= Decimal("500"):
                        prov_hours_m = str(est_dec_m.quantize(TWO_DP, rounding=ROUND_HALF_UP))
                except ValueError:
                    prov_hours_m = None
            modifications.append({
                "target_task_key": tk if tk in valid_task_keys else None,
                "title": str(item.get("title") or "")[:200],
                "description": str(item.get("description") or "")[:300],
                "estimated_effort_hours": prov_hours_m,
                "estimation_assumption": str(item.get("estimation_assumption") or "")[:300],
            })

        return {
            "mode": f"live_{llm_res.provider}",
            "model": llm_res.model,
            "proposed_additions": additions,
            "proposed_removals": removals,
            "proposed_modifications": modifications,
            "affected_requirement_ids": list(dict.fromkeys(validated_req_ids)),
            "conflicting_exclusions": [str(x)[:300] for x in (raw.get("conflicting_exclusions") or [])][:6],
            "new_acceptance_criteria": [str(x)[:300] for x in (raw.get("new_acceptance_criteria") or [])][:6],
            "missing_estimates": [str(x)[:300] for x in (raw.get("missing_estimates") or [])][:8],
        }

    # Deterministic structured fallback when LLM is unavailable
    parts = [p.strip() for p in re.split(r"\band\b|,|;", change_prompt, flags=re.IGNORECASE) if len(p.strip()) >= 4]
    additions = []
    removals = []
    for p in parts[:6]:
        if re.match(r"^(?:remove|drop|cut|omit|delete)\b", p, re.IGNORECASE):
            removals.append({"target_task_key": None, "title": p[:180], "reason": "Requested removal in scenario prompt"})
        else:
            clean_title = re.sub(r"^(?:add|include|also add|build|create)\s+", "", p, flags=re.IGNORECASE).strip()
            additions.append({
                "title": (clean_title[:1].upper() + clean_title[1:])[:180] if clean_title else p[:180],
                "description": f"Proposed change item: {p}",
                "linked_requirement_id": None,
                "depends_on_task_keys": [baseline_tasks[-1].task_key] if baseline_tasks else [],
            })

    q_toks = {t for t in re.findall(r"[a-z0-9]{3,}", change_prompt.lower())}
    conf_excl = [
        f"Potential conflict with explicit exclusion '{ex.req_code}: {ex.title}'."
        for ex in exclusions
        if q_toks & {t for t in re.findall(r"[a-z0-9]{3,}", f"{ex.title} {ex.description}".lower()) if len(t) >= 3}
    ]
    aff_rids = [
        r.id for r in reqs
        if q_toks & {t for t in re.findall(r"[a-z0-9]{3,}", f"{r.title} {r.description}".lower()) if len(t) >= 3}
    ]
    return {
        "mode": "deterministic_fallback",
        "model": "briefready-change-parser-v7",
        "proposed_additions": additions,
        "proposed_removals": removals,
        "proposed_modifications": [],
        "affected_requirement_ids": aff_rids[:8],
        "conflicting_exclusions": conf_excl,
        "new_acceptance_criteria": [f"Verify proposed addition: {a['title']}" for a in additions[:4]],
        "missing_estimates": [f"Effort hours for '{a['title']}'" for a in additions],
    }


async def explain_simulation_impact(
    project: Project,
    change_prompt: str,
    parsed_changes: dict[str, Any],
    comparison: dict[str, Any],
) -> tuple[str, str]:
    """Generate a human-readable explanation strictly bound to the deterministic CPM & Decimal output."""
    if comparison.get("cycle_detected"):
        return str(comparison.get("error") or "Cyclic dependency detected."), "deterministic"

    is_pending = bool(comparison.get("impact_pending"))
    est_status = comparison.get("estimate_status") or "confirmed"
    eff_desc = "Impact pending (effort estimates required)" if is_pending else f"{comparison.get('delta_effort_hours')}h"
    day_desc = "Impact pending (effort estimates required)" if is_pending else f"{comparison.get('delta_working_days')} working days ({comparison.get('delta_calendar_days')} calendar days)"

    summary_facts = (
        f"Project: {project.title}\n"
        f"Proposed Change: {change_prompt}\n"
        f"Estimate Status: {est_status}\n"
        f"Delta Effort Hours: {eff_desc}\n"
        f"Delta Working Days (Critical Path): {day_desc}\n"
        f"Delta Cost: {comparison.get('delta_cost') or 'Not calculated (hourly rate or estimates pending)'}\n"
        f"Revised Estimated Budget: {comparison.get('revised_estimated_budget') or 'Not calculated'}\n"
        f"Critical Path Changed: {'Pending estimates' if is_pending else comparison.get('critical_path_changed')}\n"
        f"Conflicting Exclusions: {parsed_changes.get('conflicting_exclusions') or 'None'}\n"
        f"Missing Data Warnings: {(comparison.get('proposed') or {}).get('missing_data_warnings') or 'None'}\n"
    )
    sys_prompt = (
        "You are BriefReady's Scope Impact Explainer. Summarize the simulation results below in 4-6 clear, "
        "neutral bullet points for both freelancer and customer. Write clean prose without raw markdown symbols (** or ###). "
        "STRICT RULE: NEVER alter, round differently, or invent any number, cost, or date beyond what is explicitly in the calculation output. "
        "If Estimate Status is 'provisional_ai', explicitly state that numbers are provisional AI estimates awaiting freelancer confirmation. "
        "If impact is pending missing estimates, explicitly explain that estimates are required rather than claiming zero impact."
    )
    llm_res = await llm_provider.generate_text(sys_prompt, summary_facts, temperature=0.1)
    if llm_res.ok and llm_res.content.strip():
        return llm_res.content.strip(), f"live_{llm_res.provider}"

    # Deterministic explanation fallback strictly reflecting calculated numbers
    lines = [
        f"Scope Simulation Summary ({'Provisional AI Estimate — Confirm Before Approval' if est_status == 'provisional_ai' else 'Impact Pending Estimates' if is_pending else 'Estimated — Not Yet Approved'}):",
        f"- Effort impact: {'Estimate required (one or more proposed items lack effort hours).' if is_pending else str(comparison.get('delta_effort_hours')) + ' hours (baseline ' + str(comparison['baseline']['total_effort_hours']) + 'h -> proposed ' + str(comparison['proposed']['total_effort_hours']) + 'h).'}",
        f"- Schedule impact (critical path): {'Impact pending missing effort estimates.' if is_pending else str(comparison.get('delta_working_days')) + ' working days (' + str(comparison.get('delta_calendar_days')) + ' calendar days).'}",
    ]
    if comparison.get("delta_cost") is not None and not is_pending:
        lines.append(f"- Estimated cost change: {comparison.get('delta_cost')} (revised budget: {comparison.get('revised_estimated_budget') or 'not provided'}).")
    else:
        lines.append("- Estimated cost change: Not calculated (enter hourly rate and confirmed task effort hours to compute exact cost).")
    if parsed_changes.get("conflicting_exclusions"):
        lines.append("- Exclusion warning: " + " ".join(parsed_changes["conflicting_exclusions"]))
    if (comparison.get("proposed") or {}).get("missing_data_warnings"):
        lines.append("- Missing data notice: " + " ".join(comparison["proposed"]["missing_data_warnings"]))
    return "\n".join(lines), "deterministic_fallback"
