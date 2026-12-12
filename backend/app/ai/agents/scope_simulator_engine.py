"""Scope Simulator: Deterministic What-If CPM Scheduling & Strict Decimal Financial Engine."""

from __future__ import annotations

import hashlib
import re
from collections import deque
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.entities import (
    BriefVersion,
    Project,
    ScopeSimulation,
    SimulationTaskOverride,
    Task,
    TaskDependency,
)

TWO_DP = Decimal("0.01")
_STRICT_DECIMAL_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")


def parse_decimal_strict(
    raw: Any,
    field_name: str = "value",
    *,
    min_val: Optional[Decimal] = Decimal("0"),
    max_val: Optional[Decimal] = Decimal("10000000"),
) -> Decimal:
    """Strictly parse decimal inputs; reject NaN, Infinity, booleans, scientific notation, currencies, or malformed strings."""
    if isinstance(raw, bool) or raw is None:
        raise HTTPException(status_code=400, detail=f"Invalid numeric input for '{field_name}'.")
    if isinstance(raw, (int, Decimal)):
        text = format(raw, "f") if isinstance(raw, Decimal) else str(raw)
    elif isinstance(raw, float):
        if raw != raw or raw in (float("inf"), float("-inf")):
            raise HTTPException(status_code=400, detail=f"Non-finite value rejected for '{field_name}'.")
        text = format(Decimal(str(raw)), "f")
    elif isinstance(raw, str):
        text = raw.strip()
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported numeric type for '{field_name}'.")

    if not text or not _STRICT_DECIMAL_RE.match(text):
        raise HTTPException(
            status_code=400,
            detail=f"Malformed decimal for '{field_name}': '{text}'. Use plain digits without currency symbols, commas, or scientific notation.",
        )
    try:
        dec = Decimal(text)
    except InvalidOperation:
        raise HTTPException(status_code=400, detail=f"Invalid decimal for '{field_name}'.")
    if not dec.is_finite():
        raise HTTPException(status_code=400, detail=f"Non-finite decimal rejected for '{field_name}'.")
    if min_val is not None and dec < min_val:
        raise HTTPException(status_code=400, detail=f"'{field_name}' must be >= {min_val}.")
    if max_val is not None and dec > max_val:
        raise HTTPException(status_code=400, detail=f"'{field_name}' must be <= {max_val}.")
    return dec.quantize(TWO_DP, rounding=ROUND_HALF_UP)


def estimate_task_hours(task: Task) -> tuple[Decimal, str]:
    """Derive deterministic hours from task.estimated_effort or bounded weight formula."""
    eff = (task.estimated_effort or "").strip().lower()
    if eff:
        m_hr = re.search(r"(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|hour|hours)\b", eff)
        if m_hr:
            return Decimal(m_hr.group(1)).quantize(TWO_DP, rounding=ROUND_HALF_UP), "explicit_effort"
        m_day = re.search(r"(\d+(?:\.\d+)?)\s*(?:d|day|days)\b", eff)
        if m_day:
            return (Decimal(m_day.group(1)) * Decimal("6")).quantize(TWO_DP, rounding=ROUND_HALF_UP), "explicit_days"
        m_wk = re.search(r"(\d+(?:\.\d+)?)\s*(?:w|wk|wks|week|weeks)\b", eff)
        if m_wk:
            return (Decimal(m_wk.group(1)) * Decimal("30")).quantize(TWO_DP, rounding=ROUND_HALF_UP), "explicit_weeks"
    # Weight fallback bounded >= 2h
    w = Decimal(str(max(task.weight or 1.0, 0.5)))
    hrs = max(Decimal("2.00"), (w * Decimal("4.00"))).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    return hrs, "derived_from_weight"


def get_approved_baseline_brief(db: Session, project_id: str) -> Optional[BriefVersion]:
    return (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project_id, BriefVersion.status == "approved")
        .order_by(BriefVersion.version_number.desc())
        .first()
    )


def compute_baseline_fingerprint(
    project: Project,
    approved_brief: Optional[BriefVersion],
    tasks: list[Task],
    deps: list[TaskDependency],
) -> str:
    dep_map: dict[str, list[str]] = {}
    for d in deps:
        dep_map.setdefault(d.task_id, []).append(d.depends_on_task_id)

    parts = [
        f"proj:{project.id}",
        f"brief:{approved_brief.id if approved_brief else 'draft'}:{approved_brief.content_hash if approved_brief else 'none'}",
    ]
    for t in sorted(tasks, key=lambda x: x.id):
        if not t.is_applicable:
            continue
        t_deps = ",".join(sorted(dep_map.get(t.id, [])))
        parts.append(f"t:{t.id}:{t.title}:{t.estimated_effort or ''}:{t.weight}:{t.status}:{t_deps}")
    raw = "|".join(parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def mark_project_simulations_stale(db: Session, project_id: str, reason: str) -> int:
    sims = (
        db.query(ScopeSimulation)
        .filter(ScopeSimulation.project_id == project_id, ScopeSimulation.is_stale.is_(False))
        .all()
    )
    for s in sims:
        s.is_stale = True
        s.stale_reason = reason[:240]
    return len(sims)


def compute_cpm_schedule(
    tasks_data: list[dict[str, Any]],
    *,
    team_size: int,
    daily_capacity_hours: Decimal,
    hourly_rate: Decimal,
    buffer_pct: Decimal,
    overrides: Optional[dict[str, dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Kahn topological sort + Forward/Backward Critical Path Method with strict Decimal accounting."""
    ov_map = overrides or {}
    active_nodes: dict[str, dict[str, Any]] = {}
    excluded_ids: list[str] = []

    for td in tasks_data:
        tid = td["id"]
        ov = ov_map.get(tid, {})
        if ov.get("override_status") == "excluded":
            excluded_ids.append(tid)
            continue
        raw_hours = ov.get("override_hours")
        hours = (
            parse_decimal_strict(raw_hours, f"override_hours[{tid}]", min_val=Decimal("0.5"))
            if raw_hours is not None
            else Decimal(str(td["hours"])).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        )
        if ov.get("override_status") == "expedited":
            hours = max(Decimal("1.00"), (hours * Decimal("0.80")).quantize(TWO_DP, rounding=ROUND_HALF_UP))
        dep_ids = list(ov["dependency_override_ids"]) if ov.get("dependency_override_ids") is not None else list(td.get("depends_on", []))
        active_nodes[tid] = {
            "id": tid,
            "title": td["title"],
            "hours": hours,
            "raw_depends_on": dep_ids,
        }

    # Empty schedule edge case
    if not active_nodes:
        return {
            "total_hours": "0.00",
            "duration_days": "0.00",
            "critical_path_duration_days": "0.00",
            "buffered_duration_days": "0.00",
            "total_cost": "0.00",
            "critical_path_task_ids": [],
            "excluded_task_ids": excluded_ids,
            "tasks": [],
        }

    # Build DAG restricted to active included tasks
    in_deg: dict[str, int] = {tid: 0 for tid in active_nodes}
    children: dict[str, list[str]] = {tid: [] for tid in active_nodes}
    preds: dict[str, list[str]] = {tid: [] for tid in active_nodes}

    for tid, node in active_nodes.items():
        for dep in node["raw_depends_on"]:
            if dep == tid:
                raise HTTPException(status_code=400, detail=f"Self-dependency detected on task '{node['title']}'.")
            if dep in active_nodes:
                if dep not in preds[tid]:
                    preds[tid].append(dep)
                    children[dep].append(tid)
                    in_deg[tid] += 1

    q = deque(sorted([tid for tid, deg in in_deg.items() if deg == 0]))
    topo_order: list[str] = []
    while q:
        cur = q.popleft()
        topo_order.append(cur)
        for nxt in sorted(children[cur]):
            in_deg[nxt] -= 1
            if in_deg[nxt] == 0:
                q.append(nxt)

    if len(topo_order) != len(active_nodes):
        raise HTTPException(status_code=400, detail="Circular dependency cycle detected in task graph; cannot run CPM simulation.")

    effective_daily_team_cap = (daily_capacity_hours * Decimal(team_size)).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    if effective_daily_team_cap <= Decimal("0"):
        raise HTTPException(status_code=400, detail="Effective daily team capacity must be greater than zero.")

    # Forward pass (hours per task converted to calendar days per task at team single-task throughput vs team pool)
    # Single task parallelizable up to min(team_size, 2) efficiency 0.85 when team_size > 1, bounded cleanly
    single_task_daily_cap = (
        daily_capacity_hours
        if team_size <= 1
        else (daily_capacity_hours * Decimal("1.35")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    )

    es: dict[str, Decimal] = {}
    ef: dict[str, Decimal] = {}
    dur_days_map: dict[str, Decimal] = {}
    for tid in topo_order:
        t_dur = (active_nodes[tid]["hours"] / single_task_daily_cap).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        dur_days_map[tid] = t_dur
        start = max((ef[p] for p in preds[tid]), default=Decimal("0.00"))
        es[tid] = start
        ef[tid] = (start + t_dur).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    cpm_duration = max(ef.values(), default=Decimal("0.00")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    total_hours = sum((n["hours"] for n in active_nodes.values()), Decimal("0.00")).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    # Resource-constrained total work bound: project takes max(CPM critical path, total_hours / effective_daily_team_cap)
    pool_duration = (total_hours / effective_daily_team_cap).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    raw_duration = max(cpm_duration, pool_duration).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    buffer_mult = (Decimal("1.00") + (buffer_pct / Decimal("100.00")))
    buffered_duration = (raw_duration * buffer_mult).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    # Backward pass along DAG using cpm_duration
    ls: dict[str, Decimal] = {}
    lf: dict[str, Decimal] = {}
    for tid in reversed(topo_order):
        finish = min((ls[c] for c in children[tid]), default=cpm_duration)
        lf[tid] = finish
        ls[tid] = (finish - dur_days_map[tid]).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    critical_path_ids: list[str] = []
    schedule_tasks: list[dict[str, Any]] = []
    for tid in topo_order:
        slack = (ls[tid] - es[tid]).quantize(TWO_DP, rounding=ROUND_HALF_UP)
        is_crit = slack <= Decimal("0.02")
        if is_crit:
            critical_path_ids.append(tid)
        schedule_tasks.append(
            {
                "task_id": tid,
                "title": active_nodes[tid]["title"],
                "hours": float(active_nodes[tid]["hours"]),
                "duration_days": float(dur_days_map[tid]),
                "early_start_day": float(es[tid]),
                "early_finish_day": float(ef[tid]),
                "late_start_day": float(ls[tid]),
                "late_finish_day": float(lf[tid]),
                "slack_days": float(slack),
                "is_critical": is_crit,
                "depends_on": preds[tid],
            }
        )

    base_cost = (total_hours * hourly_rate).quantize(TWO_DP, rounding=ROUND_HALF_UP)
    buffered_cost = (base_cost * buffer_mult).quantize(TWO_DP, rounding=ROUND_HALF_UP)

    return {
        "total_hours": str(total_hours),
        "duration_days": str(raw_duration),
        "critical_path_duration_days": str(cpm_duration),
        "buffered_duration_days": str(buffered_duration),
        "total_cost": str(buffered_cost),
        "critical_path_task_ids": critical_path_ids,
        "excluded_task_ids": excluded_ids,
        "tasks": schedule_tasks,
    }


def serialize_simulation(sim: ScopeSimulation, viewer_role: str) -> dict[str, Any]:
    """Serialize ScopeSimulation strictly redacting private freelancer cost/rate from customer views."""
    payload: dict[str, Any] = {
        "id": sim.id,
        "project_id": sim.project_id,
        "name": sim.name,
        "scenario_type": sim.scenario_type,
        "creator_role": sim.creator_role,
        "baseline_brief_version_id": sim.baseline_brief_version_id,
        "baseline_fingerprint": sim.baseline_fingerprint,
        "team_size": sim.team_size,
        "daily_capacity_hours": sim.daily_capacity_hours,
        "customer_quoted_rate_per_hour": sim.customer_quoted_rate_per_hour,
        "buffer_pct": sim.buffer_pct,
        "baseline_duration_days": sim.baseline_duration_days,
        "simulated_duration_days": sim.simulated_duration_days,
        "baseline_cost": sim.baseline_cost,
        "simulated_cost": sim.simulated_cost,
        "critical_path_task_ids": sim.critical_path_task_ids or [],
        "schedule_result": sim.schedule_result_json or {},
        "is_shared_with_customer": sim.is_shared_with_customer,
        "is_stale": sim.is_stale,
        "stale_reason": sim.stale_reason,
        "created_at": sim.created_at.isoformat() if sim.created_at else None,
    }
    if viewer_role == "freelancer":
        internal_rate = sim.freelancer_internal_rate_per_hour
        total_hrs_str = (sim.schedule_result_json or {}).get("total_hours", "0")
        internal_cost = None
        margin = None
        if internal_rate is not None:
            total_hrs = Decimal(str(total_hrs_str))
            internal_cost = float((total_hrs * Decimal(str(internal_rate))).quantize(TWO_DP, rounding=ROUND_HALF_UP))
            margin = float((Decimal(str(sim.simulated_cost)) - Decimal(str(internal_cost))).quantize(TWO_DP, rounding=ROUND_HALF_UP))
        payload["freelancer_internal_rate_per_hour"] = internal_rate
        payload["internal_cost_estimate"] = internal_cost
        payload["projected_margin"] = margin
    return payload
