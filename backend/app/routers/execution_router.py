"""Project Execution router: Tasks, Milestones, AI Plan Generation, Progress, Comments, Change Requests, Notifications."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.ai.agents.planning_agent import generate_suggested_plan_async
from app.ai.agents.scope_change_agent import analyze_scope_change
from app.ai.retrieval.rag_engine import index_project_record
from app.database import get_db
from app.models.entities import (
    BriefVersion,
    ChangeRequest,
    Milestone,
    Notification,
    Project,
    ProjectComment,
    Requirement,
    Task,
    TaskDependency,
    User,
)
from app.schemas.contracts import (
    ChangeRequestCreate,
    ChangeRequestReview,
    CommentCreateRequest,
    MilestoneCreateRequest,
    MilestoneUpdateRequest,
    TaskCreateRequest,
    TaskUpdateRequest,
)
from app.security.auth import content_sha256, get_current_user, log_audit, require_project_membership
from app.services.project_service import (
    compute_project_progress,
    event_bus,
    notify_project_members,
)

router = APIRouter(prefix="/api", tags=["Execution, Comments & Change Requests"])


def _serialize_task(db: Session, t: Task) -> dict[str, Any]:
    deps = db.query(TaskDependency).filter(TaskDependency.task_id == t.id).all()
    return {
        "id": t.id,
        "project_id": t.project_id,
        "milestone_id": t.milestone_id,
        "requirement_id": t.requirement_id,
        "title": t.title,
        "description": t.description,
        "status": t.status,
        "priority": t.priority,
        "weight": t.weight,
        "is_applicable": t.is_applicable,
        "is_ai_suggested": t.is_ai_suggested,
        "customer_visible": t.customer_visible,
        "required_customer_input": t.required_customer_input,
        "acceptance_check": t.acceptance_check,
        "estimated_effort": getattr(t, "estimated_effort", None),
        "assumptions": getattr(t, "assumptions", []) or [],
        "planned_date": t.planned_date,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
        "depends_on": [d.depends_on_task_id for d in deps],
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


def _serialize_milestone(m: Milestone) -> dict[str, Any]:
    return {
        "id": m.id,
        "project_id": m.project_id,
        "title": m.title,
        "description": m.description,
        "sequence_order": m.sequence_order,
        "status": m.status,
        "target_date": m.target_date,
        "completed_at": m.completed_at.isoformat() if m.completed_at else None,
    }


def _serialize_change(c: ChangeRequest) -> dict[str, Any]:
    return {
        "id": c.id,
        "project_id": c.project_id,
        "baseline_brief_id": c.baseline_brief_id,
        "requested_by_name": c.requested_by_name,
        "request_text": c.request_text,
        "classification": c.classification,
        "impact_explanation": c.impact_explanation,
        "affected_deliverables": c.affected_deliverables,
        "affected_tasks": c.affected_tasks,
        "affected_milestones": c.affected_milestones,
        "decisions_required": c.decisions_required,
        "status": c.status,
        "reviewer_note": c.reviewer_note,
        "resulting_brief_version_id": c.resulting_brief_version_id,
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "reviewed_at": c.reviewed_at.isoformat() if c.reviewed_at else None,
    }


# ---------------------------------------------------------------------------
# AI Plan Generation (Agent 10)
# ---------------------------------------------------------------------------
@router.post("/projects/{project_id}/generate-plan", status_code=status.HTTP_201_CREATED)
async def generate_project_plan(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    confirmed_reqs = (
        db.query(Requirement)
        .filter(Requirement.project_id == project.id, Requirement.status == "confirmed")
        .all()
    )
    plan = await generate_suggested_plan_async(
        project.category,
        confirmed_reqs,
        project_title=project.title,
    )

    ms_id_map: dict[str, str] = {}
    existing_ms_count = db.query(Milestone).filter(Milestone.project_id == project.id).count()
    created_milestones: list[Milestone] = []
    for ms in plan["milestones"]:
        m = Milestone(
            project_id=project.id,
            title=ms["title"],
            description=ms["description"],
            sequence_order=existing_ms_count + ms["sequence_order"],
            status="not_started",
        )
        db.add(m)
        db.flush()
        ms_id_map[ms["key"]] = m.id
        created_milestones.append(m)

    temp_to_task_id: dict[str, str] = {}
    created_tasks: list[Task] = []
    for t_spec in plan["tasks"]:
        task = Task(
            project_id=project.id,
            milestone_id=ms_id_map.get(t_spec["milestone_key"]),
            requirement_id=t_spec["requirement_id"],
            title=t_spec["title"],
            description=t_spec["description"],
            status="not_started",
            priority=t_spec["priority"],
            weight=t_spec["weight"],
            is_ai_suggested=True,
            customer_visible=True,
            required_customer_input=t_spec.get("required_customer_input"),
            acceptance_check=t_spec.get("acceptance_check"),
            estimated_effort=t_spec.get("estimated_effort"),
            assumptions=t_spec.get("assumptions") or [],
        )
        db.add(task)
        db.flush()
        temp_to_task_id[t_spec["temp_id"]] = task.id
        created_tasks.append(task)
        index_project_record(db, project.id, "task", task.id, f"Task: {task.title} - {task.description}", visibility="shared")

    for t_spec in plan["tasks"]:
        tid = temp_to_task_id[t_spec["temp_id"]]
        for dep_temp in t_spec.get("depends_on", []):
            dep_id = temp_to_task_id.get(dep_temp)
            if dep_id:
                db.add(TaskDependency(task_id=tid, depends_on_task_id=dep_id))

    if project.status == "approved":
        project.status = "active"

    log_audit(db, "ai_plan_generated", "project", project.id, project_id=project.id, user_id=current_user.id, details={"tasks": len(created_tasks)})
    db.commit()
    try:
        from app.ai.agents.briefdna_engine import sync_project_graph
        sync_project_graph(db, project.id)
        db.commit()
    except Exception:
        db.rollback()

    event_bus.publish(project.id, "plan_generated", {"tasks_count": len(created_tasks)})
    return {
        "note": plan["note"],
        "generation_mode": plan.get("generation_mode", "domain_adaptive_fallback"),
        "dag_validated": plan.get("dag_validated", True),
        "dag_warnings": plan.get("dag_warnings", []),
        "milestones": [_serialize_milestone(m) for m in created_milestones],
        "tasks": [_serialize_task(db, t) for t in created_tasks],
        "progress": compute_project_progress(db, project.id, viewer_role="freelancer"),
    }


# ---------------------------------------------------------------------------
# Milestones
# ---------------------------------------------------------------------------
@router.get("/projects/{project_id}/milestones")
def list_milestones(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    ms = db.query(Milestone).filter(Milestone.project_id == project.id).order_by(Milestone.sequence_order.asc()).all()
    return [_serialize_milestone(m) for m in ms]


@router.post("/projects/{project_id}/milestones", status_code=status.HTTP_201_CREATED)
def create_milestone(
    project_id: str,
    payload: MilestoneCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    m = Milestone(
        project_id=project.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        sequence_order=payload.sequence_order,
        target_date=payload.target_date,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return _serialize_milestone(m)


@router.patch("/milestones/{milestone_id}")
def update_milestone(
    milestone_id: str,
    payload: MilestoneUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    m = db.query(Milestone).filter(Milestone.id == milestone_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Milestone not found.")
    require_project_membership(db, m.project_id, current_user, required_role="freelancer")
    if payload.title is not None:
        m.title = payload.title.strip()
    if payload.description is not None:
        m.description = payload.description.strip()
    if payload.sequence_order is not None:
        m.sequence_order = payload.sequence_order
    if payload.target_date is not None:
        m.target_date = payload.target_date
    if payload.status is not None:
        m.status = payload.status
        m.completed_at = datetime.now(timezone.utc) if payload.status == "completed" else None
    db.commit()
    db.refresh(m)
    event_bus.publish(m.project_id, "milestone_updated", {"milestone_id": m.id, "status": m.status})
    return _serialize_milestone(m)


# ---------------------------------------------------------------------------
# Tasks & Real Progress Tracking
# ---------------------------------------------------------------------------
@router.get("/projects/{project_id}/tasks")
def list_tasks(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    q = db.query(Task).filter(Task.project_id == project.id)
    if member.role != "freelancer":
        q = q.filter(Task.customer_visible.is_(True))
    tasks = q.order_by(Task.created_at.asc()).all()
    return [_serialize_task(db, t) for t in tasks]


@router.post("/projects/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
def create_task(
    project_id: str,
    payload: TaskCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user, required_role="freelancer")
    t = Task(
        project_id=project.id,
        milestone_id=payload.milestone_id,
        requirement_id=payload.requirement_id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        status=payload.status,
        priority=payload.priority,
        weight=payload.weight,
        customer_visible=payload.customer_visible,
        required_customer_input=payload.required_customer_input,
        acceptance_check=payload.acceptance_check,
        estimated_effort=payload.estimated_effort,
        planned_date=payload.planned_date,
        completed_at=datetime.now(timezone.utc) if payload.status == "completed" else None,
    )
    db.add(t)
    db.flush()
    for dep_id in payload.depends_on:
        db.add(TaskDependency(task_id=t.id, depends_on_task_id=dep_id))
    index_project_record(
        db, project.id, "task", t.id, f"Task: {t.title} [{t.status}] - {t.description}",
        visibility="shared" if t.customer_visible else "freelancer_only",
    )
    db.commit()
    db.refresh(t)
    try:
        from app.ai.agents.briefdna_engine import sync_project_graph
        sync_project_graph(db, project.id)
    except Exception:
        pass
    event_bus.publish(project.id, "task_updated", {"task_id": t.id, "status": t.status})
    return _serialize_task(db, t)


@router.patch("/tasks/{task_id}")
def update_task(
    task_id: str,
    payload: TaskUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    t = db.query(Task).filter(Task.id == task_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Task not found.")
    project, _ = require_project_membership(db, t.project_id, current_user, required_role="freelancer")

    if payload.title is not None:
        t.title = payload.title.strip()
    if payload.description is not None:
        t.description = payload.description.strip()
    if payload.milestone_id is not None:
        t.milestone_id = payload.milestone_id or None
    if payload.priority is not None:
        t.priority = payload.priority
    if payload.weight is not None:
        t.weight = payload.weight
    if payload.is_applicable is not None:
        t.is_applicable = payload.is_applicable
    if payload.customer_visible is not None:
        t.customer_visible = payload.customer_visible
    if payload.required_customer_input is not None:
        t.required_customer_input = payload.required_customer_input
    if payload.acceptance_check is not None:
        t.acceptance_check = payload.acceptance_check
    if payload.estimated_effort is not None:
        t.estimated_effort = payload.estimated_effort
    if payload.planned_date is not None:
        t.planned_date = payload.planned_date
    if payload.status is not None:
        t.status = payload.status
        t.completed_at = datetime.now(timezone.utc) if payload.status == "completed" else None
        if payload.status in {"in_progress", "completed"} and project.status == "approved":
            project.status = "active"

    # Optional progress note attached directly to task update (persisted as shared progress update)
    note_clean = (payload.progress_note or "").strip()
    if note_clean:
        progress_comment = ProjectComment(
            project_id=project.id,
            author_id=current_user.id,
            author_name=current_user.full_name,
            author_role="freelancer",
            comment_type="feedback",
            visibility="shared",
            content=f"[Progress update · {t.title} ({t.status.replace('_', ' ')})]: {note_clean}",
        )
        db.add(progress_comment)
        index_project_record(
            db,
            project.id,
            "comment",
            t.id,
            f"Progress update on {t.title}: {note_clean}",
            visibility="shared",
        )

    # Auto-update parent milestone status based on real task completion
    if t.milestone_id:
        ms = db.query(Milestone).filter(Milestone.id == t.milestone_id).first()
        if ms:
            ms_tasks = db.query(Task).filter(Task.milestone_id == ms.id, Task.is_applicable.is_(True)).all()
            if ms_tasks and all(mt.status == "completed" for mt in ms_tasks):
                ms.status = "completed"
                ms.completed_at = datetime.now(timezone.utc)
            elif any(mt.status in {"in_progress", "completed", "under_review"} for mt in ms_tasks):
                ms.status = "in_progress"
                ms.completed_at = None

    # Auto-update project completion status from real persisted tasks
    all_app_tasks = db.query(Task).filter(Task.project_id == project.id, Task.is_applicable.is_(True)).all()
    if all_app_tasks and all(at.status == "completed" for at in all_app_tasks):
        has_approved = (
            db.query(BriefVersion)
            .filter(BriefVersion.project_id == project.id, BriefVersion.status == "approved")
            .first()
            is not None
        )
        if has_approved:
            project.status = "completed"
    elif project.status == "completed":
        project.status = "active"

    index_project_record(
        db, project.id, "task", t.id, f"Task: {t.title} [{t.status}] - {t.description}",
        visibility="shared" if t.customer_visible else "freelancer_only",
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="task_updated",
        title=f"Progress update on {project.title}",
        message=(
            f"Task '{t.title}' is now {t.status.replace('_', ' ')}: {note_clean[:140]}"
            if note_clean
            else f"Task '{t.title}' is now {t.status.replace('_', ' ')}."
        ),
    )
    log_audit(
        db,
        "task_progress_updated",
        "task",
        t.id,
        project_id=project.id,
        user_id=current_user.id,
        details={"title": t.title, "status": t.status, "note": note_clean[:160] if note_clean else None},
    )
    db.commit()
    db.refresh(t)
    progress = compute_project_progress(db, project.id, viewer_role="freelancer")
    event_bus.publish(project.id, "task_updated", {"task_id": t.id, "status": t.status, "progress_pct": progress["execution_progress_pct"]})
    return {"task": _serialize_task(db, t), "progress": progress}


@router.delete("/tasks/{task_id}")
def delete_task(
    task_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    t = db.query(Task).filter(Task.id == task_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Task not found.")
    require_project_membership(db, t.project_id, current_user, required_role="freelancer")
    pid = t.project_id
    db.delete(t)
    db.commit()
    event_bus.publish(pid, "task_deleted", {"task_id": task_id})
    return {"ok": True, "deleted_task_id": task_id}


@router.get("/projects/{project_id}/progress")
def get_progress(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    return compute_project_progress(db, project.id, viewer_role=member.role)


# ---------------------------------------------------------------------------
# Comments & Feedback (Enforcing Freelancer-Private Note Isolation!)
# ---------------------------------------------------------------------------
@router.get("/projects/{project_id}/comments")
def list_comments(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    q = db.query(ProjectComment).filter(ProjectComment.project_id == project.id)
    if member.role != "freelancer":
        q = q.filter(ProjectComment.visibility == "shared")
    comments = q.order_by(ProjectComment.created_at.asc()).all()
    return [
        {
            "id": c.id,
            "project_id": c.project_id,
            "author_id": c.author_id,
            "author_name": c.author_name,
            "author_role": c.author_role,
            "parent_id": c.parent_id,
            "comment_type": c.comment_type,
            "visibility": c.visibility,
            "content": c.content,
            "created_at": c.created_at.isoformat(),
        }
        for c in comments
    ]


@router.post("/projects/{project_id}/comments", status_code=status.HTTP_201_CREATED)
def create_comment(
    project_id: str,
    payload: CommentCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, member = require_project_membership(db, project_id, current_user)
    vis = payload.visibility
    ctype = payload.comment_type
    if member.role != "freelancer":
        vis = "shared"
        if ctype == "private_note":
            ctype = "feedback"
    elif ctype == "private_note":
        vis = "freelancer_only"

    comment = ProjectComment(
        project_id=project.id,
        author_id=current_user.id,
        author_name=current_user.full_name,
        author_role=member.role,
        parent_id=payload.parent_id,
        comment_type=ctype,
        visibility=vis,
        content=payload.content.strip(),
    )
    db.add(comment)
    db.flush()

    index_project_record(
        db,
        project.id,
        "comment",
        comment.id,
        f"{ctype.upper()} by {current_user.full_name} ({member.role}): {comment.content}",
        visibility=vis,
    )
    if vis == "shared":
        notify_project_members(
            db,
            project.id,
            exclude_user_id=current_user.id,
            kind="new_comment",
            title=f"New {ctype} on {project.title}",
            message=f"{current_user.full_name}: {comment.content[:120]}",
        )
    db.commit()
    db.refresh(comment)
    if vis == "shared":
        event_bus.publish(project.id, "comment_added", {"comment_id": comment.id, "author": current_user.full_name})
    return {
        "id": comment.id,
        "project_id": comment.project_id,
        "author_id": comment.author_id,
        "author_name": comment.author_name,
        "author_role": comment.author_role,
        "parent_id": comment.parent_id,
        "comment_type": comment.comment_type,
        "visibility": comment.visibility,
        "content": comment.content,
        "created_at": comment.created_at.isoformat(),
    }


# ---------------------------------------------------------------------------
# Change Requests & Scope Change Intelligence (Agent 11)
# ---------------------------------------------------------------------------
@router.get("/projects/{project_id}/changes")
def list_changes(
    project_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    changes = (
        db.query(ChangeRequest)
        .filter(ChangeRequest.project_id == project.id)
        .order_by(ChangeRequest.created_at.desc())
        .all()
    )
    return [_serialize_change(c) for c in changes]


@router.post("/projects/{project_id}/changes", status_code=status.HTTP_201_CREATED)
def create_change_request(
    project_id: str,
    payload: ChangeRequestCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    project, _ = require_project_membership(db, project_id, current_user)
    baseline = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id, BriefVersion.status == "approved")
        .order_by(BriefVersion.version_number.desc())
        .first()
    ) or (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id)
        .order_by(BriefVersion.version_number.desc())
        .first()
    )

    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    tasks = db.query(Task).filter(Task.project_id == project.id).all()
    milestones = db.query(Milestone).filter(Milestone.project_id == project.id).all()
    task_ids = [t.id for t in tasks]
    deps_rows = db.query(TaskDependency).filter(TaskDependency.task_id.in_(task_ids)).all() if task_ids else []
    dep_edges = [(d.task_id, d.depends_on_task_id) for d in deps_rows]

    impact = analyze_scope_change(payload.request_text, baseline, reqs, tasks, milestones, task_dependencies=dep_edges)

    cr = ChangeRequest(
        project_id=project.id,
        baseline_brief_id=baseline.id if baseline else None,
        requested_by_id=current_user.id,
        requested_by_name=current_user.full_name,
        request_text=payload.request_text.strip(),
        classification=impact["classification"],
        impact_explanation=impact["impact_explanation"],
        affected_deliverables=impact["affected_deliverables"],
        affected_tasks=impact["affected_tasks"],
        affected_milestones=impact["affected_milestones"],
        decisions_required=impact["decisions_required"],
        status="pending_review",
    )
    db.add(cr)
    db.flush()

    index_project_record(
        db,
        project.id,
        "change_request",
        cr.id,
        f"Change Request ({cr.classification}): {cr.request_text} | Impact: {cr.impact_explanation}",
        visibility="shared",
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="change_requested",
        title=f"Scope change request on {project.title}",
        message=f"{current_user.full_name} requested ({cr.classification.replace('_', ' ')}): {cr.request_text[:100]}",
    )
    log_audit(db, "change_request_created", "change_request", cr.id, project_id=project.id, user_id=current_user.id, details={"classification": cr.classification})
    db.commit()
    db.refresh(cr)
    event_bus.publish(project.id, "change_requested", {"change_id": cr.id, "classification": cr.classification})
    return _serialize_change(cr)


@router.post("/changes/{change_id}/review")
def review_change_request(
    change_id: str,
    payload: ChangeRequestReview,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cr = db.query(ChangeRequest).filter(ChangeRequest.id == change_id).first()
    if not cr:
        raise HTTPException(status_code=404, detail="Change request not found.")
    project, _ = require_project_membership(db, cr.project_id, current_user, required_role="freelancer")

    # V9 Concurrency & Staleness Guard: if this ChangeRequest originated from a ScopeSimulation,
    # revalidate its canonical baseline fingerprint inside the transaction before accepting!
    if payload.decision == "accepted":
        from app.models.entities import ScopeSimulation
        linked_sim = (
            db.query(ScopeSimulation)
            .filter(ScopeSimulation.resulting_change_request_id == cr.id, ScopeSimulation.project_id == project.id)
            .first()
        )
        if linked_sim is not None:
            from decimal import Decimal
            from app.ai.agents.scope_simulator_engine import compute_canonical_baseline_fingerprint, parse_decimal_safe
            hpd = parse_decimal_safe(linked_sim.hours_per_day_str) or Decimal("6.0")
            cur_fp, _ = compute_canonical_baseline_fingerprint(
                db, project, hours_per_day=hpd, working_days_per_week=linked_sim.working_days_per_week
            )
            if linked_sim.baseline_fingerprint and linked_sim.baseline_fingerprint != cur_fp:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot accept this simulated scope change: the underlying project baseline changed after submission. Recalculate the simulation first.",
                )
            linked_sim.status = "applied"

    cr.status = payload.decision
    cr.reviewer_note = payload.reviewer_note
    cr.reviewed_by_id = current_user.id
    cr.reviewed_at = datetime.now(timezone.utc)

    # If accepted, preserve the approved baseline and create a NEW revised draft brief version!
    if payload.decision == "accepted" and payload.create_revised_brief:
        latest = (
            db.query(BriefVersion)
            .filter(BriefVersion.project_id == project.id)
            .order_by(BriefVersion.version_number.desc())
            .first()
        )
        next_ver = (latest.version_number + 1) if latest else 1
        base_md = latest.markdown_text if latest else f"# {project.title}\n"
        updated_md = (
            base_md
            + f"\n\n## Accepted Scope Revision (v{next_ver})\n"
            + f"- **Change ({cr.classification.replace('_', ' ')}):** {cr.request_text}\n"
            + (f"- **Freelancer Note:** {payload.reviewer_note}\n" if payload.reviewer_note else "")
        )
        base_json = dict(latest.content_json or {}) if latest else {}
        checklist = list(base_json.get("deliverables_checklist", []))
        if cr.classification in {"new_requirement", "modified_requirement", "contradictory_requirement"}:
            checklist.append({"text": f"[Scope Change] {cr.request_text[:120]}", "provenance": "pending_approval", "source_quote": cr.request_text[:120]})
            base_json["deliverables_checklist"] = checklist
        base_json["markdown"] = updated_md

        new_bv = BriefVersion(
            project_id=project.id,
            version_number=next_ver,
            label=f"Revised Draft v{next_ver} (Scope Change)",
            status="under_review",
            content_json=base_json,
            markdown_text=updated_md,
            content_hash=content_sha256(updated_md),
            source_references=latest.source_references if latest else [],
            created_by_id=current_user.id,
            created_by_label=current_user.full_name,
        )
        db.add(new_bv)
        db.flush()
        cr.resulting_brief_version_id = new_bv.id

    notify_project_members(
        db,
        project.id,
        exclude_user_id=current_user.id,
        kind="change_reviewed",
        title=f"Change request {payload.decision.replace('_', ' ')} on {project.title}",
        message=f"{current_user.full_name} marked your change request as {payload.decision.replace('_', ' ')}.",
    )
    log_audit(db, "change_request_reviewed", "change_request", cr.id, project_id=project.id, user_id=current_user.id, details={"decision": payload.decision})
    db.commit()
    db.refresh(cr)
    try:
        from app.ai.agents.briefdna_engine import sync_project_graph
        sync_project_graph(db, project.id)
    except Exception:
        pass
    event_bus.publish(project.id, "change_reviewed", {"change_id": cr.id, "status": cr.status})
    return _serialize_change(cr)


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
@router.get("/notifications")
def list_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    items = (
        db.query(Notification)
        .filter(Notification.user_id == current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(30)
        .all()
    )
    return [
        {
            "id": n.id,
            "project_id": n.project_id,
            "kind": n.kind,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
            "created_at": n.created_at.isoformat(),
        }
        for n in items
    ]


@router.patch("/notifications/{notification_id}/read")
def mark_notification_read(
    notification_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    n = db.query(Notification).filter(Notification.id == notification_id, Notification.user_id == current_user.id).first()
    if not n:
        raise HTTPException(status_code=404, detail="Notification not found.")
    n.is_read = True
    db.commit()
    return {"ok": True}
