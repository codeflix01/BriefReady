"""Agent 10 — V3 Dynamic Project Planning Agent with DAG Dependency Validation.

Replaces the hardcoded 3-milestone V2 template with:
1. Live LLM dynamic execution planning tailored to the actual project domain, confirmed
   requirements, and explicit exclusions (never creating tasks for excluded or unconfirmed items).
2. Domain-adaptive phase-aware fallback when offline, generating genuinely distinct milestones,
   tasks, subtasks, logical multi-hop dependencies, effort estimates, and assumptions for
   different project types (e.g., Logo Design vs AI/RAG App vs E-Commerce vs Industrial Telemetry
   vs Healthcare Portal).
3. Strict NetworkX DAG validation ensuring zero circular dependencies and zero dangling task IDs.
4. Every generated task is transparently marked `is_ai_suggested=True` and `approval_status="pending_review"`.
"""

from __future__ import annotations

import re
from typing import Any, Optional

import networkx as nx

from app.ai.providers.llm_provider import llm_provider
from app.models.entities import Requirement

PLAN_SYSTEM_PROMPT = """You are BriefReady's V3 Dynamic Execution Planning Agent.
Generate a realistic, project-specific execution plan STRICTLY traced to the confirmed requirements provided.
Rules:
1. Tailor milestone names, count (3 to 5), and phases to THIS specific project domain (e.g., Logo Design has Concept Exploration -> Vector Refinement -> Brand Kit Delivery; AI/RAG has Data Pipeline -> Retrieval & Evaluation -> Deployment; Industrial Telemetry has Sensor Ingestion -> Alerting & Dashboard -> Field Validation).
2. NEVER create tasks for excluded requirements (`negative_constraint`) or unconfirmed features.
3. Build genuine logical task dependencies (`depends_on`) forming an acyclic DAG (e.g., schema/auth/ingestion before UI/workflows; core workflows before integration QA).
4. Do NOT fabricate fixed day durations (such as "1-2 days" or "2-3 days") solely from priority. Set `estimated_effort` to `"Effort estimation required (freelancer review)"` unless explicit assumptions are stated in `assumptions`. Include `required_customer_input` and verifiable `acceptance_check` on every task.

Return strict JSON:
{
  "milestones": [
    {"key": "ms_1", "title": "Tailored milestone name", "description": "What this phase delivers", "sequence_order": 1}
  ],
  "tasks": [
    {
      "temp_id": "T-1",
      "milestone_key": "ms_1",
      "requirement_code": "REQ-001 or null",
      "title": "Specific actionable task title",
      "description": "Concrete work description",
      "priority": "high | medium | low",
      "weight": 1.5,
      "estimated_effort": "Effort estimation required (freelancer review)",
      "assumptions": ["Specific assumption"],
      "required_customer_input": "Exact input needed from client",
      "acceptance_check": "Testable completion check",
      "depends_on": []
    }
  ]
}"""


def _validate_and_fix_dag(tasks: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool, list[str]]:
    """Validate task dependencies as a strict Directed Acyclic Graph using NetworkX."""
    valid_ids = {t["temp_id"] for t in tasks}
    warnings: list[str] = []
    G = nx.DiGraph()
    for t in tasks:
        G.add_node(t["temp_id"])

    for t in tasks:
        clean_deps: list[str] = []
        for dep in t.get("depends_on", []):
            if dep == t["temp_id"] or dep not in valid_ids:
                warnings.append(f"Removed invalid dependency '{dep}' on {t['temp_id']}.")
                continue
            G.add_edge(dep, t["temp_id"])
            if not nx.is_directed_acyclic_graph(G):
                G.remove_edge(dep, t["temp_id"])
                warnings.append(f"Broke cyclic dependency {dep} -> {t['temp_id']}.")
                continue
            clean_deps.append(dep)
        t["depends_on"] = clean_deps

    return tasks, nx.is_directed_acyclic_graph(G), warnings


def _classify_task_phase(req_title: str, req_desc: str, req_type: str, domain_kind: str) -> str:
    """Assign each requirement to a logical execution phase for multi-hop DAG construction."""
    comb = f"{req_title} {req_desc}".lower()
    if domain_kind == "creative":
        if re.search(r"guideline|palette|mood|concept|sketch|wireframe|brand\s+dir", comb):
            return "phase_1"
        if re.search(r"logo|vector|prototype|figma|layout|edit|shoot|reel|video|album|gallery", comb):
            return "phase_2"
        return "phase_3"

    if domain_kind == "ai_data":
        if re.search(r"data|ingest|document|ocr|sensor|mqtt|schema|pipeline|database|collect", comb):
            return "phase_1"
        if re.search(r"rag|model|chatbot|predict|anomaly|alert|search|vector|recommend", comb):
            return "phase_2"
        return "phase_3"

    # Web / software / mobile / hospital / ecommerce / general
    if re.search(r"auth|login|account|rbac|role|privacy|hipaa|database|schema|api|sensor|ingest|domain|hosting", comb):
        return "phase_1"
    if re.search(r"book|reserv|schedul|payment|checkout|cart|menu|catalog|dashboard|portal|monitor|track|workflow|form|search|filter|notification|alert", comb):
        return "phase_2"
    if req_type == "non_functional" or re.search(r"mobile|responsive|dark\s+mode|export|pdf|csv|offline|multi[\-\s]language|seo|speed|wcag", comb):
        return "phase_3"
    return "phase_2"


def _detect_domain_kind(project_category: str, req_corpus: str) -> str:
    low = f"{project_category} {req_corpus}".lower()
    if project_category in {"logo_design", "graphic_design", "video_editing", "content_creation"} or re.search(
        r"\b(?:logo|brand\s+identity|wedding\s+photo|album|poster|banner|video\s+edit|reel|brochure)\b", low
    ):
        return "creative"
    if project_category == "ai_ml_projects" or re.search(
        r"\b(?:chatbot|rag|llm|sensor|vibration|telemetry|iot|predictive|anomaly|ocr|machine\s+learning)\b", low
    ):
        return "ai_data"
    if re.search(r"\b(?:checkout|cart|stripe|razorpay|shopify|ecommerce|e-commerce|catalog|order)\b", low):
        return "commerce"
    if re.search(r"\b(?:patient|hospital|clinic|medical|hipaa|doctor|ehr)\b", low):
        return "healthcare"
    return "software_web"


def _dynamic_fallback_plan(
    project_category: str,
    confirmed_requirements: list[Requirement],
    project_title: str = "",
) -> dict[str, Any]:
    """Domain-adaptive, phase-aware execution plan generator with genuine multi-hop DAG dependencies."""
    active_reqs = [
        r for r in confirmed_requirements
        if r.status == "confirmed" and r.requirement_type not in {"negative_constraint", "timeline", "budget"}
    ]
    exclusions = [r.title for r in confirmed_requirements if r.requirement_type == "negative_constraint"]
    req_corpus = " ".join(f"{r.title} {r.description}" for r in active_reqs) + " " + project_title
    domain_kind = _detect_domain_kind(project_category, req_corpus)

    # Domain-tailored milestone templates (distinct per domain, NEVER one fixed 3-phase script!)
    milestone_blueprints: dict[str, list[tuple[str, str, str]]] = {
        "creative": [
            ("ms_1", "Creative Brief Lock & Visual Direction", "Align references, brand positioning, and deliverable format specifications."),
            ("ms_2", "Concept Exploration & Initial Drafts", "Produce initial creative concepts/drafts tied strictly to confirmed deliverables."),
            ("ms_3", "Refinement, Client Revisions & Format Production", "Incorporate agreed revision rounds and finalize print/digital masters."),
            ("ms_4", "Final Asset Package & Handover", "Deliver source files, usage documentation, and obtain final sign-off."),
        ],
        "ai_data": [
            ("ms_1", "Data / Signal Ingestion & Architecture Setup", "Establish data/sensor ingestion schemas, privacy boundaries, and baseline environment."),
            ("ms_2", "Core Intelligence, Modeling & Alerting Pipeline", "Implement retrieval/inference/anomaly detection logic against confirmed requirements."),
            ("ms_3", "User Interface, Monitoring & Controls", "Build operator/user-facing views, alerts, and review workflows."),
            ("ms_4", "Accuracy Evaluation, Field Testing & Deployment", "Validate output reliability, edge cases, and production readiness."),
        ],
        "commerce": [
            ("ms_1", "Storefront Architecture & Catalog Schema", "Define product/catalog structure, navigation, and confirmed scope boundaries."),
            ("ms_2", "Core Storefront & Transactional Workflows", "Implement confirmed browsing, cart/checkout, or inquiry flows."),
            ("ms_3", "Responsive Polish, Performance & QA", "Verify mobile responsiveness, security checks, and end-to-end user journeys."),
            ("ms_4", "Launch Readiness & Handover", "Configure production deployment, domain handoff, and client walkthrough."),
        ],
        "healthcare": [
            ("ms_1", "Privacy Architecture, Access Controls & Data Model", "Design patient/staff roles, security controls, and appointment/intake data schemas."),
            ("ms_2", "Core Clinical Scheduling & Patient Workflows", "Implement confirmed booking, intake, and staff management features."),
            ("ms_3", "Responsive UX, Compliance Checks & QA", "Validate accessibility, role isolation, and end-to-end appointment flows."),
            ("ms_4", "Staff Onboarding & Production Go-Live", "Complete acceptance testing, documentation, and controlled launch."),
        ],
        "software_web": [
            ("ms_1", "Architecture, Data Model & Scope Baseline", "Finalize system structure, data schemas, and required client asset handoff."),
            ("ms_2", "Core Feature & Workflow Implementation", "Build all customer-confirmed functional capabilities and user flows."),
            ("ms_3", "Cross-Device Polish, Integrations & Edge Cases", "Deliver confirmed non-functional standards (mobile responsiveness, exports, integrations)."),
            ("ms_4", "End-to-End QA & Production Handover", "Verify every confirmed deliverable against acceptance checks and complete launch."),
        ],
    }

    bp = milestone_blueprints.get(domain_kind, milestone_blueprints["software_web"])
    milestones = [
        {"key": k, "title": t, "description": d, "sequence_order": idx}
        for idx, (k, t, d) in enumerate(bp, start=1)
    ]

    tasks: list[dict[str, Any]] = []
    idx = 1

    # Kickoff anchor task tailored to domain
    kickoff_title = {
        "creative": "Lock creative direction, brand assets & deliverable formats",
        "ai_data": "Finalize data/sensor specifications, access & evaluation metrics",
        "healthcare": "Confirm patient privacy boundaries, clinic roles & intake fields",
        "commerce": "Confirm catalog structure, product assets & launch baseline",
        "software_web": "Confirm brief baseline, architecture & client content handoff",
    }[domain_kind]

    tasks.append({
        "temp_id": f"T-{idx}",
        "milestone_key": "ms_1",
        "requirement_id": None,
        "title": kickoff_title,
        "description": f"Establish approved baseline for {project_title or project_category.replace('_', ' ')} before build begins."
        + (f" Respect explicit exclusions: {', '.join(exclusions[:3])}." if exclusions else ""),
        "priority": "high",
        "weight": 1.0,
        "estimated_effort": "Effort estimation required (freelancer review)",
        "assumptions": ["Client provides timely feedback on open clarification items; no binding schedule implied."],
        "required_customer_input": "Approve brief baseline and provide initial brand/data/domain inputs.",
        "acceptance_check": "Both freelancer and customer sign off on the same brief version.",
        "approval_status": "ai_suggested_pending_review",
        "depends_on": [],
    })
    kickoff_id = "T-1"
    idx += 1

    phase1_ids: list[str] = []
    phase2_ids: list[str] = []
    phase3_ids: list[str] = []

    for req in active_reqs:
        phase = _classify_task_phase(req.title, req.description, req.requirement_type, domain_kind)
        tid = f"T-{idx}"
        if phase == "phase_1":
            ms_key = "ms_1"
            deps = [kickoff_id]
            phase1_ids.append(tid)
        elif phase == "phase_2":
            ms_key = "ms_2"
            # Multi-hop dependency: Phase 2 core workflows depend on Phase 1 foundation tasks (if any), else kickoff
            deps = list(phase1_ids[:2]) if phase1_ids else [kickoff_id]
            phase2_ids.append(tid)
        else:
            ms_key = "ms_3"
            # Multi-hop dependency: Phase 3 polish/exports/responsive depend on Phase 2 core workflows
            deps = list(phase2_ids[:3]) if phase2_ids else (list(phase1_ids[:2]) if phase1_ids else [kickoff_id])
            phase3_ids.append(tid)

        # V4 Policy (Section 7): Never invent fixed day durations solely from priority!
        effort = "Effort estimation required (freelancer review)"

        tasks.append({
            "temp_id": tid,
            "milestone_key": ms_key,
            "requirement_id": req.id,
            "title": f"Deliver: {req.title}",
            "description": f"Implement confirmed requirement ({req.req_code}): {req.description}",
            "priority": req.priority or "medium",
            "weight": 2.0 if req.priority == "high" else (1.5 if req.priority == "medium" else 1.0),
            "estimated_effort": effort,
            "assumptions": [f"Scoped strictly to confirmed statement for {req.req_code}; excluded items remain out of scope."],
            "required_customer_input": f"Confirm domain details/assets required for '{req.title}'.",
            "acceptance_check": f"Verified working outcome satisfying '{req.title}' with zero critical defects.",
            "approval_status": "ai_suggested_pending_review",
            "depends_on": deps,
        })
        idx += 1

    if not (phase1_ids or phase2_ids or phase3_ids):
        tid = f"T-{idx}"
        phase2_ids.append(tid)
        tasks.append({
            "temp_id": tid,
            "milestone_key": "ms_2",
            "requirement_id": None,
            "title": f"Execute core {project_category.replace('_', ' ')} deliverable",
            "description": "Build primary agreed deliverable once scope items are confirmed.",
            "priority": "high",
            "weight": 2.0,
            "estimated_effort": "Effort estimation required (freelancer review)",
            "assumptions": ["Core scope confirmed before execution; freelancer supplies actual effort estimate."],
            "required_customer_input": "Confirmed core deliverables.",
            "acceptance_check": "Deliverable satisfies approved brief.",
            "approval_status": "ai_suggested_pending_review",
            "depends_on": [kickoff_id],
        })
        idx += 1

    # Final QA & handover depends on latest active phase (true multi-hop DAG!)
    final_deps = phase3_ids or phase2_ids or phase1_ids or [kickoff_id]
    qa_title = {
        "creative": "Final creative proofing, format export & asset handover",
        "ai_data": "End-to-end accuracy evaluation, field validation & deployment handover",
        "healthcare": "Clinical workflow QA, privacy verification & launch sign-off",
        "commerce": "Storefront QA, mobile/browser verification & launch handover",
        "software_web": "End-to-end acceptance QA, responsive check & final handover",
    }[domain_kind]

    tasks.append({
        "temp_id": f"T-{idx}",
        "milestone_key": "ms_4",
        "requirement_id": None,
        "title": qa_title,
        "description": "Verify every confirmed requirement against acceptance checks and hand over final deliverables.",
        "priority": "high",
        "weight": 1.5,
        "estimated_effort": "Effort estimation required (freelancer review)",
        "assumptions": ["All prerequisite implementation tasks completed; freelancer confirms actual QA window."],
        "required_customer_input": "Final walkthrough approval and sign-off.",
        "acceptance_check": "100% of confirmed checklist deliverables verified and approved.",
        "approval_status": "ai_suggested_pending_review",
        "depends_on": final_deps,
    })

    # Drop empty intermediate milestones cleanly so every milestone has real tasks
    used_ms = {t["milestone_key"] for t in tasks}
    milestones = [m for m in milestones if m["key"] in used_ms]
    for order, m in enumerate(milestones, start=1):
        m["sequence_order"] = order

    validated_tasks, is_dag, dag_warnings = _validate_and_fix_dag(tasks)
    return {
        "milestones": milestones,
        "tasks": validated_tasks,
        "domain_kind": domain_kind,
        "generation_mode": "domain_adaptive_fallback",
        "dag_validated": is_dag,
        "dag_warnings": dag_warnings,
        "excluded_scope_respected": exclusions,
        "note": (
            f"AI-suggested {domain_kind.replace('_', ' ')} execution plan traced strictly to {len(active_reqs)} confirmed requirement(s) "
            f"(validated DAG). Review, edit, or approve tasks before committing binding dates."
        ),
    }


async def generate_suggested_plan_async(
    project_category: str,
    confirmed_requirements: list[Requirement],
    project_title: str = "",
    allow_llm: bool = True,
) -> dict[str, Any]:
    """V3 Live-first Dynamic Execution Plan Generator with strict DAG & exclusion validation."""
    active_reqs = [
        r for r in confirmed_requirements
        if r.status == "confirmed" and r.requirement_type not in {"negative_constraint", "timeline", "budget"}
    ]
    exclusions = [r for r in confirmed_requirements if r.requirement_type == "negative_constraint"]
    code_to_id = {r.req_code: r.id for r in active_reqs if r.req_code}

    if allow_llm and active_reqs:
        req_lines = "\n".join(
            f"- {r.req_code} [{r.priority} | {r.requirement_type}]: {r.title} — {r.description}"
            for r in active_reqs
        )
        excl_lines = "\n".join(f"- EXCLUDED: {r.title}" for r in exclusions) or "- None"
        user_prompt = (
            f"Project Title: {project_title or project_category.replace('_', ' ')}\n"
            f"Category: {project_category}\n\n"
            f"Confirmed Requirements (create tasks ONLY for these):\n{req_lines}\n\n"
            f"Explicit Exclusions (NEVER create tasks for these):\n{excl_lines}\n\n"
            "Generate a tailored milestone & task execution plan with realistic multi-hop dependencies."
        )
        llm_res = await llm_provider.generate_json(PLAN_SYSTEM_PROMPT, user_prompt, temperature=0.2)
        if llm_res.ok and llm_res.parsed_json:
            raw_ms = llm_res.parsed_json.get("milestones", [])
            raw_tasks = llm_res.parsed_json.get("tasks", [])
            if isinstance(raw_ms, list) and isinstance(raw_tasks, list) and len(raw_ms) >= 2 and len(raw_tasks) >= 2:
                ms_list: list[dict[str, Any]] = []
                ms_keys: set[str] = set()
                for i, m in enumerate(raw_ms[:6], start=1):
                    if not isinstance(m, dict) or not m.get("title"):
                        continue
                    k = str(m.get("key") or f"ms_{i}")
                    ms_keys.add(k)
                    ms_list.append({
                        "key": k,
                        "title": str(m["title"])[:180],
                        "description": str(m.get("description") or "")[:400],
                        "sequence_order": i,
                    })

                excl_terms = {
                    tok
                    for r in exclusions
                    for tok in re.findall(r"[a-z]{4,}", r.title.lower())
                    if tok not in {"required", "constraint", "person", "offline", "online"}
                }
                task_list: list[dict[str, Any]] = []
                default_ms = ms_list[0]["key"] if ms_list else "ms_1"
                for i, t in enumerate(raw_tasks[:20], start=1):
                    if not isinstance(t, dict) or not t.get("title"):
                        continue
                    title_str = str(t["title"]).strip()[:200]
                    # Guard: never allow a task targeting an explicitly excluded feature!
                    if excl_terms and any(et in title_str.lower() for et in excl_terms) and "exclude" not in title_str.lower():
                        continue
                    mk = str(t.get("milestone_key") or default_ms)
                    if mk not in ms_keys:
                        mk = default_ms
                    prio = str(t.get("priority", "medium")).lower()
                    if prio not in {"high", "medium", "low"}:
                        prio = "medium"
                    rc = str(t.get("requirement_code") or "").strip()
                    task_list.append({
                        "temp_id": str(t.get("temp_id") or f"T-{i}"),
                        "milestone_key": mk,
                        "requirement_id": code_to_id.get(rc),
                        "title": title_str,
                        "description": str(t.get("description") or title_str)[:500],
                        "priority": prio,
                        "weight": float(t.get("weight") or (2.0 if prio == "high" else 1.0)),
                        "estimated_effort": (
                            f"AI assumption (review required): {str(t.get('estimated_effort'))[:42]}"
                            if (t.get("estimated_effort") and t.get("assumptions") and "required" not in str(t.get("estimated_effort")).lower())
                            else "Effort estimation required (freelancer review)"
                        ),
                        "assumptions": [str(a) for a in (t.get("assumptions") or [])[:3]],
                        "required_customer_input": str(t.get("required_customer_input") or "Review and feedback at milestone check.")[:300],
                        "acceptance_check": str(t.get("acceptance_check") or f"Verified completion of '{title_str}'.")[:300],
                        "approval_status": "ai_suggested_pending_review",
                        "depends_on": [str(d) for d in (t.get("depends_on") or [])],
                    })

                if len(ms_list) >= 2 and len(task_list) >= 2:
                    validated_tasks, is_dag, dag_warnings = _validate_and_fix_dag(task_list)
                    return {
                        "milestones": ms_list,
                        "tasks": validated_tasks,
                        "generation_mode": f"live_{llm_res.provider}",
                        "dag_validated": is_dag,
                        "dag_warnings": dag_warnings,
                        "excluded_scope_respected": [r.title for r in exclusions],
                        "note": (
                            f"Live AI ({llm_res.provider}/{llm_res.model}) suggested execution plan traced to "
                            f"{len(active_reqs)} confirmed requirement(s) with validated DAG dependencies. "
                            "Review and approve before committing binding schedules."
                        ),
                    }

    return _dynamic_fallback_plan(project_category, confirmed_requirements, project_title=project_title)


def generate_suggested_plan(
    project_category: str,
    confirmed_requirements: list[Requirement],
    project_title: str = "",
) -> dict[str, Any]:
    """Synchronous entry point (uses domain-adaptive phase-aware DAG planner)."""
    return _dynamic_fallback_plan(project_category, confirmed_requirements, project_title=project_title)
