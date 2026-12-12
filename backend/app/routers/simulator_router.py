"""Scope Simulator Router: Isolated What-If CPM & Decimal Financial Modeling."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.ai.agents.scope_simulator_engine import (
    compute_baseline_fingerprint,
    compute_cpm_schedule,
    estimate_task_hours,
    get_approved_baseline_brief,
    parse_decimal_strict,
    serialize_simulation,
)
from app.database import get_db
from app.models.entities import (
    ScopeSimulation,
    SimulationTaskOverride,
    Task,
    TaskDependency,
    User,
)
from app.security.auth import get_current_user, log_audit, require_project_membership
from app.services.project_service import notify_project_members

router = APIRouter(prefix="/api", tags=["Scope Simulator"])


class TaskOverrideIn(BaseModel):
    task_id: str
    override_hours: Optional[Any] = None
    override_status: str = Field(default="included", pattern="^(included|excluded|expedited)$")
    dependency_override_ids: Optional[list[str]] = None
    note: Optional[str] = Field(default=None, max_length=300)


class CreateSimulationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    scenario_type: str = Field(
        default="custom_what_if",
        pattern="^(baseline|schedule_compression|budget_cap|team_scaling|custom_what_if)$",
    )
    team_size: int = Field(default=1, ge=1, le=20)
    daily_capacity_hours: Any = 6
    customer_quoted_rate_per_hour: Any = 50
    freelancer_internal_rate_per_hour: Optional[Any] = None
    buffer_pct: Any = 15
    share_with_customer: bool = False
    task_overrides: list[TaskOverrideIn] = Field(default_factory=list)


def _load_task_inputs(db: Session, project_id: str) -> tuple[list[Task], list[TaskDependency], list[dict[str, Any]]]:
    tasks = (
        db.query(Task)
        .filter(Task.project_id == project_id, Task.is_applicable.is_(True))
        .order_by(Task.created_at.asc())
        .all()
    )
    task_ids = [t.id for t in tasks]
    deps = (
        db.query(TaskDependency).filter(TaskDependency.task_id.in_(task_ids)).all()
        if task_ids
        else []
    )
    dep_map: dict[str, list[str]] = {}
    for d in deps:
        dep_map.setdefault(d.task_id, []).append(d.depends_on_task_id)

    task_dicts = []
    for t in tasks:
        hrs, est_mode = estimate_task_hours(t)
        task_dicts.append(
            {
                "id": t.id,
                "title": t.title,
                "hours": hrs,
                "estimate_source": est_mode,
                "depends_on": dep_map.get(t.id, []),
            }
        )
    return tasks, deps, task_dicts


@router.get("/projects/{project_id}/simulations")
def list_simulations(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    approved_brief = get_approved_baseline_brief(db, project.id)
    tasks, deps, task_dicts = _load_task_inputs(db, project.id)
    current_fp = compute_baseline_fingerprint(project, approved_brief, tasks, deps)

    q = db.query(ScopeSimulation).filter(ScopeSimulation.project_id == project.id)
    if member.role != "freelancer":
        q = q.filter(ScopeSimulation.is_shared_with_customer.is_(True))
    sims = q.order_by(ScopeSimulation.created_at.desc()).all()

    dirty = False
    for sim in sims:
        if not sim.is_stale and sim.baseline_fingerprint != current_fp:
            sim.is_stale = True
            sim.stale_reason = "Approved brief, tasks, or dependencies changed after simulation was computed."
            dirty = True
    if dirty:
        db.commit()

    return {
        "project_id": project.id,
        "approved_baseline_brief_id": approved_brief.id if approved_brief else None,
        "current_baseline_fingerprint": current_fp,
        "task_count": len(task_dicts),
        "simulations": [serialize_simulation(s, member.role) for s in sims],
    }


@router.post("/projects/{project_id}/simulations", status_code=status.HTTP_201_CREATED)
def create_simulation(
    project_id: str,
    payload: CreateSimulationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    if member.role != "freelancer" and payload.freelancer_internal_rate_per_hour is not None:
        raise HTTPException(status_code=403, detail="Only freelancers may configure internal freelancer rates.")

    daily_cap = parse_decimal_strict(payload.daily_capacity_hours, "daily_capacity_hours", min_val=Decimal("0.5"), max_val=Decimal("24"))
    quoted_rate = parse_decimal_strict(payload.customer_quoted_rate_per_hour, "customer_quoted_rate_per_hour", min_val=Decimal("0"), max_val=Decimal("100000"))
    buffer_pct = parse_decimal_strict(payload.buffer_pct, "buffer_pct", min_val=Decimal("0"), max_val=Decimal("200"))
    internal_rate = (
        parse_decimal_strict(payload.freelancer_internal_rate_per_hour, "freelancer_internal_rate_per_hour", min_val=Decimal("0"), max_val=Decimal("100000"))
        if payload.freelancer_internal_rate_per_hour is not None
        else None
    )

    approved_brief = get_approved_baseline_brief(db, project.id)
    tasks, deps, task_dicts = _load_task_inputs(db, project.id)
    if not task_dicts:
        raise HTTPException(status_code=400, detail="Generate or add execution tasks before running a Scope Simulator scenario.")

    baseline_fp = compute_baseline_fingerprint(project, approved_brief, tasks, deps)

    # Baseline schedule (1x team capacity, standard 6h/day, 15% buffer unless specified) vs Simulated what-if
    baseline_res = compute_cpm_schedule(
        task_dicts,
        team_size=1,
        daily_capacity_hours=daily_cap,
        hourly_rate=quoted_rate,
        buffer_pct=Decimal("15.00"),
        overrides={},
    )

    ov_dict: dict[str, dict[str, Any]] = {}
    valid_task_ids = {t.id for t in tasks}
    for ov in payload.task_overrides:
        if ov.task_id not in valid_task_ids:
            raise HTTPException(status_code=400, detail=f"Task '{ov.task_id}' does not belong to this project.")
        ov_dict[ov.task_id] = {
            "override_hours": ov.override_hours,
            "override_status": ov.override_status,
            "dependency_override_ids": ov.dependency_override_ids,
            "note": ov.note,
        }

    sim_res = compute_cpm_schedule(
        task_dicts,
        team_size=payload.team_size,
        daily_capacity_hours=daily_cap,
        hourly_rate=quoted_rate,
        buffer_pct=buffer_pct,
        overrides=ov_dict,
    )

    sim = ScopeSimulation(
        project_id=project.id,
        created_by_id=current_user.id,
        creator_role=member.role,
        name=payload.name.strip(),
        scenario_type=payload.scenario_type,
        baseline_brief_version_id=approved_brief.id if approved_brief else None,
        baseline_fingerprint=baseline_fp,
        team_size=payload.team_size,
        daily_capacity_hours=float(daily_cap),
        freelancer_internal_rate_per_hour=float(internal_rate) if (internal_rate is not None and member.role == "freelancer") else None,
        customer_quoted_rate_per_hour=float(quoted_rate),
        buffer_pct=float(buffer_pct),
        baseline_duration_days=float(Decimal(baseline_res["buffered_duration_days"])),
        simulated_duration_days=float(Decimal(sim_res["buffered_duration_days"])),
        baseline_cost=float(Decimal(baseline_res["total_cost"])),
        simulated_cost=float(Decimal(sim_res["total_cost"])),
        critical_path_task_ids=sim_res["critical_path_task_ids"],
        schedule_result_json=sim_res,
        is_shared_with_customer=bool(payload.share_with_customer) if member.role == "freelancer" else True,
        is_stale=False,
    )
    db.add(sim)
    db.flush()

    for tid, ov_data in ov_dict.items():
        oh = (
            float(parse_decimal_strict(ov_data["override_hours"], "override_hours", min_val=Decimal("0.5")))
            if ov_data["override_hours"] is not None
            else None
        )
        db.add(
            SimulationTaskOverride(
                simulation_id=sim.id,
                project_id=project.id,
                task_id=tid,
                override_hours=oh,
                override_status=ov_data["override_status"],
                dependency_override_ids=ov_data["dependency_override_ids"],
                note=ov_data["note"],
            )
        )

    log_audit(
        db,
        "scope_simulation_created",
        "scope_simulation",
        sim.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"scenario_type": sim.scenario_type, "simulated_cost": sim.simulated_cost, "simulated_duration_days": sim.simulated_duration_days},
    )
    db.commit()
    db.refresh(sim)
    return serialize_simulation(sim, member.role)


@router.post("/simulations/{sim_id}/share")
def toggle_share_simulation(
    sim_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sim = db.query(ScopeSimulation).filter(ScopeSimulation.id == sim_id).first()
    if not sim:
        raise HTTPException(status_code=404, detail="Scope simulation not found.")
    project, _ = require_project_membership(db, sim.project_id, current_user, required_role="freelancer")

    approved_brief = get_approved_baseline_brief(db, project.id)
    tasks, deps, _ = _load_task_inputs(db, project.id)
    current_fp = compute_baseline_fingerprint(project, approved_brief, tasks, deps)
    if sim.is_stale or sim.baseline_fingerprint != current_fp:
        sim.is_stale = True
        sim.stale_reason = "Task or approved brief baseline drifted after this simulation ran."
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Simulation is stale against current tasks or approved brief. Re-run scenario before sharing with customer.",
        )

    sim.is_shared_with_customer = not sim.is_shared_with_customer
    if sim.is_shared_with_customer:
        notify_project_members(
            db,
            project.id,
            exclude_user_id=current_user.id,
            kind="simulation_shared",
            title=f"New what-if scenario shared: {sim.name}",
            message=f"{current_user.full_name} shared a simulated timeline ({sim.simulated_duration_days}d) and quote estimate.",
        )
    db.commit()
    db.refresh(sim)
    return serialize_simulation(sim, "freelancer")


@router.delete("/simulations/{sim_id}")
def delete_simulation(
    sim_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sim = db.query(ScopeSimulation).filter(ScopeSimulation.id == sim_id).first()
    if not sim:
        raise HTTPException(status_code=404, detail="Simulation not found.")
    project, member = require_project_membership(db, sim.project_id, current_user)
    if member.role != "freelancer" and sim.created_by_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the creator or freelancer may delete this simulation.")
    db.delete(sim)
    db.commit()
    return {"ok": True, "deleted_simulation_id": sim_id}
