"""Scope Simulator Router — Isolated What-If Scenarios, Comparison, Stale Detection & Approval Handoff."""

from __future__ import annotations

import copy
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.briefdna_engine import sync_project_graph
from app.ai.agents.scope_simulator_engine import (
    SimTaskNode,
    capture_project_snapshot,
    compare_baseline_and_proposed,
    compute_canonical_baseline_fingerprint,
    compute_cpm_schedule,
    compute_scenario_content_hash,
    explain_simulation_impact,
    parse_decimal_safe,
    parse_decimal_strict,
    understand_proposed_change,
)
from app.database import get_db
from app.models.entities import (
    BriefVersion,
    ChangeRequest,
    Project,
    ScopeSimulation,
    SimulationTaskOverride,
    Task,
    User,
)
from app.security.auth import get_current_user, log_audit, require_project_membership
from app.services.project_service import event_bus, notify_project_members

router = APIRouter(prefix="/api", tags=["Scope Simulator (What-If Impact Engine)"])


class TaskOverrideIn(BaseModel):
    operation: str = Field(default="add", pattern="^(add|modify|remove)$")
    target_task_id: Optional[str] = None
    task_key: str = Field(..., min_length=1, max_length=80)
    title: str = Field(..., min_length=2, max_length=220)
    effort_hours: Optional[str] = None
    duration_days: Optional[str] = None
    extra_cost: str = "0.00"
    depends_on_keys: list[str] = Field(default_factory=list)
    linked_requirement_id: Optional[str] = None
    notes: str = ""


class SimulationCreateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=220)
    change_prompt: str = Field(..., min_length=5, max_length=4000)
    hourly_rate: Optional[str] = None
    baseline_budget: Optional[str] = None
    proposed_customer_price: Optional[str] = None
    currency: str = Field(default="USD", min_length=3, max_length=12)
    hours_per_day: str = "6.0"
    working_days_per_week: int = Field(default=5, ge=1, le=7)
    assumptions: list[str] = Field(default_factory=list)
    task_overrides: list[TaskOverrideIn] = Field(default_factory=list)


class SimulationUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=220)
    hourly_rate: Optional[str] = None
    baseline_budget: Optional[str] = None
    proposed_customer_price: Optional[str] = None
    currency: Optional[str] = Field(default=None, min_length=3, max_length=12)
    hours_per_day: Optional[str] = None
    working_days_per_week: Optional[int] = Field(default=None, ge=1, le=7)
    assumptions: Optional[list[str]] = None
    task_overrides: Optional[list[TaskOverrideIn]] = None


class SimulationCompareRequest(BaseModel):
    simulation_ids: list[str] = Field(..., min_length=1, max_length=5)


def _check_staleness(db: Session, project: Project, sim: ScopeSimulation) -> tuple[bool, Optional[str]]:
    """V8 Canonical Baseline Fingerprint validation — catches brief edits, task duration/effort changes,
    dependency edits, milestone changes, and task additions/removals even when task count is unchanged."""
    hpd = parse_decimal_safe(sim.hours_per_day_str) or Decimal("6.0")
    cur_fp, cur_state = compute_canonical_baseline_fingerprint(
        db, project, hours_per_day=hpd, working_days_per_week=sim.working_days_per_week
    )
    reasons: list[str] = []
    if sim.baseline_fingerprint and sim.baseline_fingerprint != cur_fp:
        cur_brief_hash = (cur_state.get("brief") or {}).get("content_hash")
        cur_task_count = len(cur_state.get("tasks") or [])
        if sim.baseline_brief_hash and cur_brief_hash and sim.baseline_brief_hash != cur_brief_hash:
            reasons.append("Project brief content changed after this simulation was created.")
        elif sim.baseline_task_count != cur_task_count:
            reasons.append(f"Project task count changed ({sim.baseline_task_count} -> {cur_task_count}).")
        else:
            reasons.append("Baseline task durations, dependencies, milestones, or requirements changed since this simulation ran.")
        return True, " ".join(reasons)

    # Fallback for pre-V8 rows without baseline_fingerprint
    cur_brief_hash = (cur_state.get("brief") or {}).get("content_hash")
    cur_task_count = len(cur_state.get("tasks") or [])
    if sim.baseline_brief_hash and cur_brief_hash and sim.baseline_brief_hash != cur_brief_hash:
        reasons.append("Project brief content changed after this simulation was created.")
    if sim.baseline_task_count != cur_task_count:
        reasons.append(f"Project task count changed ({sim.baseline_task_count} -> {cur_task_count}).")
    if reasons:
        return True, " ".join(reasons)
    return False, None


def _apply_overrides_to_nodes(
    baseline_nodes: list[SimTaskNode],
    overrides: list[SimulationTaskOverride],
) -> list[SimTaskNode]:
    node_map: dict[str, SimTaskNode] = {
        n.task_key: SimTaskNode(
            task_key=n.task_key,
            title=n.title,
            effort_hours=n.effort_hours,
            duration_days=n.duration_days,
            extra_cost=n.extra_cost,
            depends_on=list(n.depends_on),
            milestone_id=n.milestone_id,
            requirement_id=n.requirement_id,
            status=n.status,
            change_tag="baseline",
        )
        for n in baseline_nodes
    }
    for ov in overrides:
        eff = parse_decimal_safe(ov.effort_hours_str)
        dur = parse_decimal_safe(ov.duration_days_str)
        extra = parse_decimal_safe(ov.extra_cost_str) or Decimal("0.00")
        if ov.operation == "remove":
            tgt = ov.target_task_id or ov.task_key
            if tgt in node_map:
                node_map[tgt].change_tag = "removed"
        elif ov.operation == "modify":
            tgt = ov.target_task_id or ov.task_key
            if tgt in node_map:
                existing = node_map[tgt]
                existing.title = ov.title
                if eff is not None:
                    existing.effort_hours = eff
                if dur is not None:
                    existing.duration_days = dur
                existing.extra_cost = extra
                if ov.depends_on_keys_json is not None:
                    existing.depends_on = list(ov.depends_on_keys_json)
                existing.change_tag = "modified"
            else:
                node_map[ov.task_key] = SimTaskNode(
                    task_key=ov.task_key,
                    title=ov.title,
                    effort_hours=eff,
                    duration_days=dur,
                    extra_cost=extra,
                    depends_on=list(ov.depends_on_keys_json or []),
                    requirement_id=ov.linked_requirement_id,
                    change_tag="added",
                )
        else:  # add
            node_map[ov.task_key] = SimTaskNode(
                task_key=ov.task_key,
                title=ov.title,
                effort_hours=eff,
                duration_days=dur,
                extra_cost=extra,
                depends_on=list(ov.depends_on_keys_json or []),
                requirement_id=ov.linked_requirement_id,
                change_tag="added",
            )
    return list(node_map.values())


def _sanitize_calculation_for_viewer(calc: dict, viewer_role: str) -> dict:
    """Strip internal freelancer hourly rates, labor execution costs, and margins from customer payloads."""
    if viewer_role == "freelancer" or not isinstance(calc, dict):
        return calc
    out = copy.deepcopy(calc)
    for side in ("baseline", "proposed"):
        if isinstance(out.get(side), dict):
            out[side].pop("labor_cost", None)
            out[side].pop("total_estimated_cost", None)
    fb = out.get("financial_breakdown")
    if isinstance(fb, dict):
        has_cust_price = fb.get("proposed_customer_price") is not None
        for priv_key in ("baseline_execution_cost", "proposed_execution_cost", "additional_labor_cost", "cost_reduction"):
            fb.pop(priv_key, None)
        if not has_cust_price:
            out["delta_cost"] = None
            out["revised_estimated_budget"] = None
        if isinstance(fb.get("unknown_cost_items"), list):
            fb["unknown_cost_items"] = [
                msg for msg in fb["unknown_cost_items"]
                if "hourly rate" not in str(msg).lower() and "labor execution" not in str(msg).lower()
            ]
    return out


def _serialize_simulation(db: Session, project: Project, sim: ScopeSimulation, viewer_role: str = "freelancer") -> dict:
    stale, reason = _check_staleness(db, project, sim)
    if stale != sim.is_stale or reason != sim.stale_reason:
        sim.is_stale = stale
        sim.stale_reason = reason
        db.commit()
    return {
        "id": sim.id,
        "project_id": sim.project_id,
        "title": sim.title,
        "change_prompt": sim.change_prompt,
        "created_by_role": sim.created_by_role,
        "baseline_brief_id": sim.baseline_brief_id,
        "baseline_brief_hash": sim.baseline_brief_hash,
        "baseline_fingerprint": sim.baseline_fingerprint,
        "baseline_mode": sim.baseline_mode,
        "scenario_revision": sim.scenario_revision,
        "scenario_content_hash": sim.scenario_content_hash,
        "currency": sim.currency,
        "baseline_task_count": sim.baseline_task_count,
        "status": sim.status,
        "is_stale": sim.is_stale,
        "stale_reason": sim.stale_reason,
        "hourly_rate": sim.hourly_rate_str if viewer_role == "freelancer" else None,
        "baseline_budget": sim.baseline_budget_str,
        "proposed_customer_price": sim.proposed_customer_price_str,
        "hours_per_day": sim.hours_per_day_str,
        "working_days_per_week": sim.working_days_per_week,
        "parsed_changes": sim.parsed_changes_json or {},
        "assumptions": sim.assumptions_json or [],
        "calculation": _sanitize_calculation_for_viewer(sim.calculation_json or {}, viewer_role),
        "impact_explanation": sim.impact_explanation,
        "explanation_mode": sim.explanation_mode,
        "resulting_change_request_id": sim.resulting_change_request_id,
        "overrides": [
            {
                "id": ov.id,
                "operation": ov.operation,
                "target_task_id": ov.target_task_id,
                "task_key": ov.task_key,
                "title": ov.title,
                "effort_hours": ov.effort_hours_str,
                "duration_days": ov.duration_days_str,
                "extra_cost": ov.extra_cost_str,
                "depends_on_keys": ov.depends_on_keys_json or [],
                "linked_requirement_id": ov.linked_requirement_id,
                "notes": ov.notes,
            }
            for ov in sim.overrides
        ],
        "created_at": sim.created_at.isoformat() if sim.created_at else None,
        "updated_at": sim.updated_at.isoformat() if sim.updated_at else None,
    }


@router.get("/projects/{project_id}/simulations")
def list_simulations(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    sims = (
        db.query(ScopeSimulation)
        .filter(ScopeSimulation.project_id == project.id, ScopeSimulation.status != "discarded")
        .order_by(ScopeSimulation.created_at.desc())
        .all()
    )
    return [_serialize_simulation(db, project, s, viewer_role=member.role) for s in sims]


@router.post("/projects/{project_id}/simulations", status_code=status.HTTP_201_CREATED)
async def create_simulation(
    project_id: str,
    payload: SimulationCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    try:
        hpd = parse_decimal_strict(payload.hours_per_day, allow_negative=False, field_name="hours_per_day") or Decimal("6.0")
        rate = parse_decimal_strict(payload.hourly_rate, allow_negative=False, field_name="hourly_rate")
        budget = parse_decimal_strict(payload.baseline_budget, allow_negative=False, field_name="baseline_budget")
        cust_price = parse_decimal_strict(payload.proposed_customer_price, allow_negative=False, field_name="proposed_customer_price")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if hpd <= Decimal("0") or hpd > Decimal("24"):
        raise HTTPException(status_code=400, detail="hours_per_day must be between 0.5 and 24.")
    clean_currency = (payload.currency or "USD").strip().upper()[:12]

    snapshot, baseline_nodes = capture_project_snapshot(db, project, hours_per_day=hpd)
    baseline_fp, _ = compute_canonical_baseline_fingerprint(
        db, project, hours_per_day=hpd, working_days_per_week=payload.working_days_per_week
    )
    parsed = await understand_proposed_change(db, project, payload.change_prompt, baseline_nodes)

    sim = ScopeSimulation(
        project_id=project.id,
        created_by_id=current_user.id,
        created_by_role=member.role,
        title=(payload.title or f"Scenario: {payload.change_prompt[:64]}").strip(),
        change_prompt=payload.change_prompt.strip(),
        baseline_brief_id=snapshot["baseline_brief_id"],
        baseline_brief_hash=snapshot["baseline_brief_hash"],
        baseline_fingerprint=baseline_fp,
        baseline_mode=snapshot.get("baseline_mode", "exploratory_draft"),
        scenario_revision=1,
        currency=clean_currency,
        baseline_task_count=snapshot["baseline_task_count"],
        status="saved",
        hourly_rate_str=str(rate) if rate is not None else None,
        baseline_budget_str=str(budget) if budget is not None else None,
        proposed_customer_price_str=str(cust_price) if cust_price is not None else None,
        hours_per_day_str=str(hpd),
        working_days_per_week=payload.working_days_per_week,
        parsed_changes_json=parsed,
        snapshot_json=snapshot,
        assumptions_json=payload.assumptions or [
            f"Working schedule assumption: {hpd} hours/day, {payload.working_days_per_week} working days/week.",
            "Estimated scenario only — does not alter approved project brief, tasks, or budget until mutually approved.",
        ],
    )
    db.add(sim)
    db.flush()

    # Build overrides: user-supplied overrides take priority; otherwise materialize AI-parsed additions/modifications/removals.
    # AI-assisted estimates are explicitly marked provisional until reviewed & confirmed by the freelancer.
    overrides_objs: list[SimulationTaskOverride] = []
    provisional_keys: list[str] = []
    if payload.task_overrides:
        for ov in payload.task_overrides:
            try:
                if ov.effort_hours is not None:
                    parse_decimal_strict(ov.effort_hours, allow_negative=False, field_name="override effort_hours")
                if ov.duration_days is not None:
                    parse_decimal_strict(ov.duration_days, allow_negative=False, field_name="override duration_days")
                parse_decimal_strict(ov.extra_cost, allow_negative=False, field_name="override extra_cost")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            obj = SimulationTaskOverride(
                simulation_id=sim.id,
                operation=ov.operation,
                target_task_id=ov.target_task_id,
                task_key=ov.task_key,
                title=ov.title,
                effort_hours_str=ov.effort_hours,
                duration_days_str=ov.duration_days,
                extra_cost_str=ov.extra_cost,
                depends_on_keys_json=ov.depends_on_keys,
                linked_requirement_id=ov.linked_requirement_id,
                notes=ov.notes,
            )
            db.add(obj)
            overrides_objs.append(obj)
    else:
        for idx, add_item in enumerate(parsed.get("proposed_additions") or [], start=1):
            est_h = add_item.get("estimated_effort_hours")
            assumption = (add_item.get("estimation_assumption") or "").strip()
            desc = (add_item.get("description") or "").strip()
            note_parts = [p for p in [f"[Provisional AI Estimate] {assumption}" if est_h and assumption else ("[Provisional AI Estimate]" if est_h else ""), desc] if p]
            t_key = f"sim_add_{idx}"
            if est_h:
                provisional_keys.append(t_key)
            obj = SimulationTaskOverride(
                simulation_id=sim.id,
                operation="add",
                task_key=t_key,
                title=add_item["title"],
                effort_hours_str=str(est_h) if est_h else None,
                duration_days_str=None,
                extra_cost_str="0.00",
                depends_on_keys_json=add_item.get("depends_on_task_keys") or [],
                linked_requirement_id=add_item.get("linked_requirement_id"),
                notes=" — ".join(note_parts),
            )
            db.add(obj)
            overrides_objs.append(obj)
        for idx, mod_item in enumerate(parsed.get("proposed_modifications") or [], start=1):
            t_key = mod_item.get("target_task_key")
            if not t_key:
                continue
            est_h = mod_item.get("estimated_effort_hours")
            assumption = (mod_item.get("estimation_assumption") or "").strip()
            desc = (mod_item.get("description") or "").strip()
            note_parts = [p for p in [f"[Provisional AI Estimate] {assumption}" if est_h and assumption else ("[Provisional AI Estimate]" if est_h else ""), desc] if p]
            if est_h:
                provisional_keys.append(t_key)
            obj = SimulationTaskOverride(
                simulation_id=sim.id,
                operation="modify",
                target_task_id=t_key,
                task_key=t_key,
                title=mod_item.get("title") or "Modified task",
                effort_hours_str=str(est_h) if est_h else None,
                duration_days_str=None,
                extra_cost_str="0.00",
                depends_on_keys_json=[],
                notes=" — ".join(note_parts),
            )
            db.add(obj)
            overrides_objs.append(obj)
        for idx, rem_item in enumerate(parsed.get("proposed_removals") or [], start=1):
            if rem_item.get("target_task_key"):
                obj = SimulationTaskOverride(
                    simulation_id=sim.id,
                    operation="remove",
                    target_task_id=rem_item["target_task_key"],
                    task_key=rem_item["target_task_key"],
                    title=rem_item.get("title") or "Removed task",
                    notes=rem_item.get("reason") or "",
                )
                db.add(obj)
                overrides_objs.append(obj)
    db.flush()

    baseline_calc = compute_cpm_schedule(baseline_nodes, hourly_rate=rate, baseline_budget=budget, hours_per_day=hpd, working_days_per_week=payload.working_days_per_week)
    proposed_nodes = _apply_overrides_to_nodes(baseline_nodes, overrides_objs)
    proposed_calc = compute_cpm_schedule(proposed_nodes, hourly_rate=rate, baseline_budget=budget, hours_per_day=hpd, working_days_per_week=payload.working_days_per_week)
    comparison = compare_baseline_and_proposed(baseline_calc, proposed_calc, baseline_budget=budget, proposed_customer_price=cust_price)

    if not payload.task_overrides and not overrides_objs:
        comparison["impact_pending"] = True
        comparison["estimate_status"] = "pending_estimates"
    elif provisional_keys and not comparison.get("impact_pending"):
        comparison["estimate_status"] = "provisional_ai"
        comparison["provisional_override_keys"] = provisional_keys
        parsed = {**parsed, "provisional_override_keys": provisional_keys}
        sim.parsed_changes_json = parsed
        sim.assumptions_json = list(sim.assumptions_json or []) + [
            "AI-assisted provisional effort estimates applied — review, edit, and confirm estimates before submitting for approval."
        ]

    explanation, exp_mode = await explain_simulation_impact(project, payload.change_prompt, parsed, comparison)

    sim.calculation_json = comparison
    sim.impact_explanation = explanation
    sim.explanation_mode = exp_mode
    sim.scenario_content_hash = compute_scenario_content_hash(
        baseline_fingerprint=baseline_fp,
        hourly_rate=sim.hourly_rate_str,
        baseline_budget=sim.baseline_budget_str,
        proposed_customer_price=sim.proposed_customer_price_str,
        currency=sim.currency,
        hours_per_day=sim.hours_per_day_str,
        working_days_per_week=sim.working_days_per_week,
        overrides_payload=[
            {"operation": o.operation, "task_key": o.task_key, "effort": o.effort_hours_str, "dur": o.duration_days_str, "extra": o.extra_cost_str, "deps": o.depends_on_keys_json}
            for o in overrides_objs
        ],
    )
    log_audit(db, "scope_simulation_created", "scope_simulation", sim.id, project_id=project.id, user_id=current_user.id, details={"cycle_detected": comparison.get("cycle_detected", False), "baseline_mode": sim.baseline_mode})
    db.commit()
    db.refresh(sim)
    return _serialize_simulation(db, project, sim, viewer_role=member.role)


@router.patch("/projects/{project_id}/simulations/{sim_id}")
async def update_simulation(
    project_id: str,
    sim_id: str,
    payload: SimulationUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    sim = db.query(ScopeSimulation).filter(ScopeSimulation.id == sim_id, ScopeSimulation.project_id == project.id).first()
    if not sim:
        raise HTTPException(status_code=404, detail="Simulation scenario not found.")

    if payload.title is not None:
        sim.title = payload.title.strip()
    try:
        if payload.hourly_rate is not None:
            r_dec = parse_decimal_strict(payload.hourly_rate, allow_negative=False, field_name="hourly_rate")
            sim.hourly_rate_str = str(r_dec) if r_dec is not None else None
        if payload.baseline_budget is not None:
            b_dec = parse_decimal_strict(payload.baseline_budget, allow_negative=False, field_name="baseline_budget")
            sim.baseline_budget_str = str(b_dec) if b_dec is not None else None
        if payload.proposed_customer_price is not None:
            cp_dec = parse_decimal_strict(payload.proposed_customer_price, allow_negative=False, field_name="proposed_customer_price")
            sim.proposed_customer_price_str = str(cp_dec) if cp_dec is not None else None
        if payload.currency is not None:
            sim.currency = payload.currency.strip().upper()[:12]
        if payload.hours_per_day is not None:
            h_dec = parse_decimal_strict(payload.hours_per_day, allow_negative=False, field_name="hours_per_day") or Decimal("6.0")
            if h_dec <= Decimal("0") or h_dec > Decimal("24"):
                raise HTTPException(status_code=400, detail="hours_per_day must be between 0.5 and 24.")
            sim.hours_per_day_str = str(h_dec)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.working_days_per_week is not None:
        sim.working_days_per_week = payload.working_days_per_week
    if payload.assumptions is not None:
        sim.assumptions_json = payload.assumptions

    if payload.task_overrides is not None:
        for old in list(sim.overrides):
            db.delete(old)
        db.flush()
        for ov in payload.task_overrides:
            db.add(
                SimulationTaskOverride(
                    simulation_id=sim.id,
                    operation=ov.operation,
                    target_task_id=ov.target_task_id,
                    task_key=ov.task_key,
                    title=ov.title,
                    effort_hours_str=ov.effort_hours,
                    duration_days_str=ov.duration_days,
                    extra_cost_str=ov.extra_cost,
                    depends_on_keys_json=ov.depends_on_keys,
                    linked_requirement_id=ov.linked_requirement_id,
                    notes=ov.notes,
                )
            )
        db.flush()
    db.flush()
    db.refresh(sim)

    hpd = parse_decimal_safe(sim.hours_per_day_str) or Decimal("6.0")
    rate = parse_decimal_safe(sim.hourly_rate_str)
    budget = parse_decimal_safe(sim.baseline_budget_str)
    cust_price = parse_decimal_safe(sim.proposed_customer_price_str)

    # Reconstruct baseline from stored isolated snapshot
    snap_tasks = (sim.snapshot_json or {}).get("tasks") or []
    baseline_nodes = [
        SimTaskNode(
            task_key=t["task_key"],
            title=t["title"],
            effort_hours=parse_decimal_safe(t.get("effort_hours")),
            depends_on=list(t.get("depends_on") or []),
            milestone_id=t.get("milestone_id"),
            requirement_id=t.get("requirement_id"),
            change_tag="baseline",
        )
        for t in snap_tasks
    ]
    baseline_calc = compute_cpm_schedule(baseline_nodes, hourly_rate=rate, baseline_budget=budget, hours_per_day=hpd, working_days_per_week=sim.working_days_per_week)
    proposed_nodes = _apply_overrides_to_nodes(baseline_nodes, list(sim.overrides))
    proposed_calc = compute_cpm_schedule(proposed_nodes, hourly_rate=rate, baseline_budget=budget, hours_per_day=hpd, working_days_per_week=sim.working_days_per_week)
    comparison = compare_baseline_and_proposed(baseline_calc, proposed_calc, baseline_budget=budget, proposed_customer_price=cust_price)
    parsed_json = dict(sim.parsed_changes_json or {})
    if payload.task_overrides is not None:
        parsed_json["provisional_override_keys"] = []
        sim.parsed_changes_json = parsed_json
    elif parsed_json.get("provisional_override_keys") and not comparison.get("impact_pending"):
        comparison["estimate_status"] = "provisional_ai"
        comparison["provisional_override_keys"] = parsed_json.get("provisional_override_keys")
    explanation, exp_mode = await explain_simulation_impact(project, sim.change_prompt, parsed_json, comparison)

    sim.calculation_json = comparison
    sim.impact_explanation = explanation
    sim.explanation_mode = exp_mode
    sim.scenario_revision = int(sim.scenario_revision or 1) + 1
    sim.scenario_content_hash = compute_scenario_content_hash(
        baseline_fingerprint=sim.baseline_fingerprint or "",
        hourly_rate=sim.hourly_rate_str,
        baseline_budget=sim.baseline_budget_str,
        proposed_customer_price=sim.proposed_customer_price_str,
        currency=sim.currency,
        hours_per_day=sim.hours_per_day_str,
        working_days_per_week=sim.working_days_per_week,
        overrides_payload=[
            {"operation": o.operation, "task_key": o.task_key, "effort": o.effort_hours_str, "dur": o.duration_days_str, "extra": o.extra_cost_str, "deps": o.depends_on_keys_json}
            for o in sim.overrides
        ],
    )
    db.commit()
    db.refresh(sim)
    return _serialize_simulation(db, project, sim, viewer_role=member.role)


@router.post("/projects/{project_id}/simulations/compare")
def compare_simulations(
    project_id: str,
    payload: SimulationCompareRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    sims = (
        db.query(ScopeSimulation)
        .filter(ScopeSimulation.project_id == project.id, ScopeSimulation.id.in_(payload.simulation_ids))
        .all()
    )
    scenarios_out = []
    for s in sims:
        c = _sanitize_calculation_for_viewer(s.calculation_json or {}, member.role)
        scenarios_out.append(
            {
                "id": s.id,
                "title": s.title,
                "status": s.status,
                "is_stale": _check_staleness(db, project, s)[0],
                "delta_effort_hours": c.get("delta_effort_hours"),
                "delta_working_days": c.get("delta_working_days"),
                "delta_calendar_days": c.get("delta_calendar_days"),
                "delta_cost": c.get("delta_cost"),
                "revised_estimated_budget": c.get("revised_estimated_budget"),
                "critical_path_changed": c.get("critical_path_changed"),
                "cycle_detected": c.get("cycle_detected", False),
            }
        )
    return {"project_id": project.id, "scenarios": scenarios_out}


@router.post("/projects/{project_id}/simulations/{sim_id}/submit-for-approval")
def submit_simulation_for_approval(
    project_id: str,
    sim_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Hand off a validated simulation to the formal ChangeRequest + Mutual Approval workflow (never mutating approved briefs directly!)."""
    project, _ = require_project_membership(db, project_id, current_user)
    sim = db.query(ScopeSimulation).filter(ScopeSimulation.id == sim_id, ScopeSimulation.project_id == project.id).first()
    if not sim:
        raise HTTPException(status_code=404, detail="Simulation scenario not found.")
    if (sim.calculation_json or {}).get("cycle_detected"):
        raise HTTPException(status_code=400, detail="Cannot submit a simulation containing cyclic task dependencies.")
    if (sim.calculation_json or {}).get("impact_pending"):
        raise HTTPException(
            status_code=400,
            detail="One or more proposed scope items require effort estimates. Enter estimates and recalculate before submitting for mutual approval.",
        )
    if (sim.calculation_json or {}).get("estimate_status") == "provisional_ai":
        raise HTTPException(
            status_code=409,
            detail="Provisional AI estimates must be reviewed and confirmed (click Confirm Estimates & Recalculate) before submitting for mutual approval.",
        )
    stale, reason = _check_staleness(db, project, sim)
    if stale:
        raise HTTPException(status_code=409, detail=f"Simulation is stale and must be re-run against the latest project baseline: {reason}")

    approved_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id, BriefVersion.status == "approved")
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    baseline_brief = approved_brief or (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    cr = ChangeRequest(
        project_id=project.id,
        baseline_brief_id=baseline_brief.id if baseline_brief else None,
        requested_by_id=current_user.id,
        requested_by_name=current_user.full_name,
        request_text=f"[Simulated Scenario rev.{sim.scenario_revision} ({sim.baseline_mode}): {sim.title}] {sim.change_prompt}",
        classification="new_requirement",
        impact_explanation=sim.impact_explanation,
        affected_deliverables=[ov.title for ov in sim.overrides],
        affected_tasks=(sim.calculation_json or {}).get("proposed", {}).get("downstream_affected_tasks", []),
        affected_milestones=[],
        decisions_required=(sim.parsed_changes_json or {}).get("missing_estimates", []),
        status="pending_review",
    )
    db.add(cr)
    db.flush()
    sim.status = "submitted_for_approval"
    sim.resulting_change_request_id = cr.id
    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="scope_simulation_submitted",
        title=f"Simulated scope change submitted for review",
        message=f"{current_user.full_name} submitted scenario '{sim.title}' for mutual review and approval.",
    )
    log_audit(db, "scope_simulation_submitted", "scope_simulation", sim.id, project_id=project.id, user_id=current_user.id, details={"change_request_id": cr.id})
    db.commit()
    sync_project_graph(db, project.id)
    event_bus.publish(project.id, "change_request_created", {"change_request_id": cr.id})
    return {"ok": True, "simulation_id": sim.id, "change_request_id": cr.id, "status": sim.status}


@router.post("/projects/{project_id}/simulations/{sim_id}/recalculate")
async def recalculate_stale_simulation(
    project_id: str,
    sim_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Recalculate a stale scenario against the current project baseline snapshot while preserving user overrides."""
    project, member = require_project_membership(db, project_id, current_user)
    sim = db.query(ScopeSimulation).filter(ScopeSimulation.id == sim_id, ScopeSimulation.project_id == project.id).first()
    if not sim:
        raise HTTPException(status_code=404, detail="Simulation scenario not found.")

    hpd = parse_decimal_safe(sim.hours_per_day_str) or Decimal("6.0")
    rate = parse_decimal_safe(sim.hourly_rate_str)
    budget = parse_decimal_safe(sim.baseline_budget_str)
    cust_price = parse_decimal_safe(sim.proposed_customer_price_str)

    snapshot, baseline_nodes = capture_project_snapshot(db, project, hours_per_day=hpd)
    baseline_fp, _ = compute_canonical_baseline_fingerprint(
        db, project, hours_per_day=hpd, working_days_per_week=sim.working_days_per_week
    )
    sim.baseline_brief_id = snapshot["baseline_brief_id"]
    sim.baseline_brief_hash = snapshot["baseline_brief_hash"]
    sim.baseline_fingerprint = baseline_fp
    sim.baseline_mode = snapshot.get("baseline_mode", "exploratory_draft")
    sim.baseline_task_count = snapshot["baseline_task_count"]
    sim.snapshot_json = snapshot
    sim.is_stale = False
    sim.stale_reason = None
    sim.scenario_revision = int(sim.scenario_revision or 1) + 1
    sim.scenario_content_hash = compute_scenario_content_hash(
        baseline_fingerprint=baseline_fp,
        hourly_rate=sim.hourly_rate_str,
        baseline_budget=sim.baseline_budget_str,
        proposed_customer_price=sim.proposed_customer_price_str,
        currency=sim.currency,
        hours_per_day=sim.hours_per_day_str,
        working_days_per_week=sim.working_days_per_week,
        overrides_payload=[
            {"operation": o.operation, "task_key": o.task_key, "effort": o.effort_hours_str, "dur": o.duration_days_str, "extra": o.extra_cost_str, "deps": o.depends_on_keys_json}
            for o in sim.overrides
        ],
    )

    baseline_calc = compute_cpm_schedule(baseline_nodes, hourly_rate=rate, baseline_budget=budget, hours_per_day=hpd, working_days_per_week=sim.working_days_per_week)
    proposed_nodes = _apply_overrides_to_nodes(baseline_nodes, list(sim.overrides))
    proposed_calc = compute_cpm_schedule(proposed_nodes, hourly_rate=rate, baseline_budget=budget, hours_per_day=hpd, working_days_per_week=sim.working_days_per_week)
    comparison = compare_baseline_and_proposed(baseline_calc, proposed_calc, baseline_budget=budget, proposed_customer_price=cust_price)
    parsed_json = dict(sim.parsed_changes_json or {})
    if parsed_json.get("provisional_override_keys") and not comparison.get("impact_pending"):
        comparison["estimate_status"] = "provisional_ai"
        comparison["provisional_override_keys"] = parsed_json.get("provisional_override_keys")
    explanation, exp_mode = await explain_simulation_impact(project, sim.change_prompt, parsed_json, comparison)

    sim.calculation_json = comparison
    sim.impact_explanation = explanation
    sim.explanation_mode = exp_mode
    log_audit(db, "scope_simulation_recalculated", "scope_simulation", sim.id, project_id=project.id, user_id=current_user.id)
    db.commit()
    db.refresh(sim)
    return _serialize_simulation(db, project, sim, viewer_role=member.role)


@router.delete("/projects/{project_id}/simulations/{sim_id}")
def discard_simulation(
    project_id: str,
    sim_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    sim = db.query(ScopeSimulation).filter(ScopeSimulation.id == sim_id, ScopeSimulation.project_id == project.id).first()
    if not sim:
        raise HTTPException(status_code=404, detail="Simulation scenario not found.")
    sim.status = "discarded"
    db.commit()
    return {"ok": True, "id": sim.id, "status": "discarded"}
