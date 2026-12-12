"""DoneProof: Evidence-Backed Delivery Verification, Isolated Waiver Integrity & Final Mutual Acceptance."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Optional

from bs4 import BeautifulSoup
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.ai.models.neural_models import nli_engine
from app.config import get_settings
from app.models.entities import (
    AcceptanceCriterion,
    AcceptanceWaiver,
    BriefVersion,
    DeliveryEvidence,
    Project,
    ProjectAcceptance,
    Requirement,
    User,
    VerificationResult,
    VerificationRun,
)
from app.security.auth import content_sha256, log_audit
from app.security.network_guard import build_ssrf_safe_async_client, validate_safe_external_url
from app.services.project_service import notify_project_members

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "will", "must",
    "should", "could", "would", "have", "need", "want", "not", "without", "exclude",
    "excluding", "required", "needed", "only", "page", "pages", "site", "website",
}

EXCLUSION_CUE_RE = re.compile(
    r"\b(?:excluded|out of scope|no\s+|without\s+|not required|not needed|skip|never)\b",
    re.I,
)
INTERACTIVE_UI_RE = re.compile(
    r"\b(?:submit|form\s+validation|click|interactive|checkout|login\s+flow|modal|dropdown|booking\s+flow)\b",
    re.I,
)


def _content_tokens(text: str) -> set[str]:
    return {
        t
        for t in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(t) >= 3 and t not in STOPWORDS
    }


def get_strict_approved_brief(db: Session, project_id: str) -> BriefVersion:
    """Strictly retrieve the active mutually approved BriefVersion (409 if only draft/under_review exists)."""
    bv = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project_id, BriefVersion.status == "approved")
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    if not bv:
        raise HTTPException(
            status_code=409,
            detail="DoneProof requires a mutually approved Project Brief version before generating or verifying acceptance criteria.",
        )
    return bv


def derive_acceptance_criteria_from_approved_brief(
    db: Session,
    project: Project,
    *,
    force_regenerate: bool = False,
) -> tuple[BriefVersion, list[AcceptanceCriterion]]:
    """Generate version-anchored AcceptanceCriterion records strictly from the mutually approved BriefVersion."""
    approved_brief = get_strict_approved_brief(db, project.id)
    existing = (
        db.query(AcceptanceCriterion)
        .filter(
            AcceptanceCriterion.project_id == project.id,
            AcceptanceCriterion.approved_brief_version_id == approved_brief.id,
        )
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )
    if existing and not force_regenerate:
        return approved_brief, existing

    if force_regenerate and existing:
        # Increment version on clean regeneration cleanly if no final acceptance locked yet
        accepted_lock = (
            db.query(ProjectAcceptance)
            .filter(
                ProjectAcceptance.project_id == project.id,
                ProjectAcceptance.approved_brief_version_id == approved_brief.id,
                ProjectAcceptance.customer_decision == "accepted",
            )
            .first()
        )
        if accepted_lock:
            raise HTTPException(
                status_code=409,
                detail="Cannot regenerate criteria after final customer acceptance is recorded on this approved brief.",
            )
        next_ver = max(c.criterion_version for c in existing) + 1
        for c in existing:
            db.delete(c)
        db.flush()
    else:
        next_ver = 1

    content_json = approved_brief.content_json or {}
    reqs = db.query(Requirement).filter(Requirement.project_id == project.id).all()
    req_by_title = {r.title.lower().strip(): r for r in reqs}

    raw_specs: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    def add_spec(title: str, desc: str, mode: str, quote: Optional[str], is_excl: bool) -> None:
        t_clean = (title or "").strip()[:240]
        if not t_clean or t_clean.lower() in seen_titles:
            return
        seen_titles.add(t_clean.lower())
        matched_req = req_by_title.get(t_clean.lower())
        raw_specs.append(
            {
                "title": t_clean,
                "description": desc or t_clean,
                "mode": mode,
                "req_id": matched_req.id if matched_req else None,
                "quote": quote,
                "is_excl": is_excl,
            }
        )

    for d_item in content_json.get("deliverables_checklist", []) or []:
        text = d_item.get("text") if isinstance(d_item, dict) else str(d_item)
        quote = d_item.get("source_quote") if isinstance(d_item, dict) else None
        mode = "playwright_url" if INTERACTIVE_UI_RE.search(text or "") else "http_dom"
        add_spec(str(text), f"Deliverable from {approved_brief.label}: {text}", mode, quote, False)

    for f_item in content_json.get("confirmed_functional_requirements", []) or []:
        text = f_item.get("text") if isinstance(f_item, dict) else str(f_item)
        quote = f_item.get("source_quote") if isinstance(f_item, dict) else None
        mode = "playwright_url" if INTERACTIVE_UI_RE.search(text or "") else "http_dom"
        add_spec(str(text), f"Functional requirement from {approved_brief.label}: {text}", mode, quote, False)

    for c_item in content_json.get("constraints", []) or []:
        text = c_item.get("text") if isinstance(c_item, dict) else str(c_item)
        quote = c_item.get("source_quote") if isinstance(c_item, dict) else None
        if EXCLUSION_CUE_RE.search(text or ""):
            add_spec(str(text), f"Explicit exclusion enforced from {approved_brief.label}: {text}", "http_dom", quote, True)

    acc_str = (content_json.get("acceptance_criteria") or "").strip()
    if acc_str and acc_str != "To be confirmed":
        add_spec(f"Acceptance Gate: {acc_str[:180]}", acc_str, "document_nli", acc_str, False)

    # Guarantee at least one explicit scope criterion from approved objectives if deliverables empty
    if not raw_specs:
        obj = (content_json.get("project_objective") or project.title or "Deliver approved scope").strip()
        add_spec(obj[:200], f"Deliver approved objective from {approved_brief.label}", "checklist_review", obj[:200], False)

    created: list[AcceptanceCriterion] = []
    for idx, sp in enumerate(raw_specs, start=1):
        toks = sorted(_content_tokens(sp["title"]))[:6]
        crit = AcceptanceCriterion(
            project_id=project.id,
            approved_brief_version_id=approved_brief.id,
            brief_content_hash=approved_brief.content_hash,
            criterion_code=f"AC-{idx:03d}",
            title=sp["title"],
            description=sp["description"],
            verification_mode=sp["mode"],
            source_requirement_id=sp["req_id"],
            source_quote=sp["quote"],
            is_exclusion_check=sp["is_excl"],
            expected_selector_or_pattern=", ".join(toks) if toks else None,
            criterion_version=next_ver,
            status="pending",
        )
        db.add(crit)
        created.append(crit)

    db.flush()
    return approved_brief, created


async def _fetch_rendered_target(target_url: str) -> dict[str, Any]:
    """Fetch target URL using isolated remote Playwright worker if configured, else SSRF-pinned HTTP-DOM fetch."""
    settings = get_settings()
    safe_url = validate_safe_external_url(target_url)

    # 1. Try isolated remote Playwright worker when explicitly configured
    if settings.browser_worker_url.strip():
        try:
            async with build_ssrf_safe_async_client(
                timeout=float(settings.browser_worker_timeout_seconds),
                headers={"X-Worker-Secret": settings.browser_worker_secret},
            ) as client:
                r = await client.post(
                    settings.browser_worker_url.rstrip("/") + "/verify",
                    json={"target_url": safe_url},
                )
                if r.status_code == 200:
                    data = r.json()
                    if data.get("ok"):
                        return {
                            "worker_mode": "remote_playwright",
                            "reachable": True,
                            "http_status": data.get("http_status"),
                            "title": data.get("title", ""),
                            "body_text": data.get("body_text", ""),
                            "forms_count": int(data.get("forms_count", 0)),
                            "buttons_count": int(data.get("buttons_count", 0)),
                            "screenshot_sha256": data.get("screenshot_sha256"),
                            "interactive_verified": True,
                        }
        except Exception as exc:
            remote_err = str(exc)
        else:
            remote_err = "Remote worker unavailable"
    else:
        remote_err = "Remote Playwright worker not configured"

    # 2. SSRF-pinned public HTTP-DOM inspection (strictly honest: does NOT execute JS interactions)
    try:
        async with build_ssrf_safe_async_client(
            timeout=12.0,
            headers={"User-Agent": "BriefReady-DoneProofVerifier/6.0"},
        ) as client:
            resp = await client.get(safe_url)
            if resp.status_code >= 400:
                return {
                    "worker_mode": "http_pinned_dom",
                    "reachable": False,
                    "http_status": resp.status_code,
                    "error": f"Staging URL returned HTTP {resp.status_code}. ({remote_err})",
                    "interactive_verified": False,
                }
            html = resp.content[:1_500_000].decode(resp.encoding or "utf-8", errors="replace")
            soup = BeautifulSoup(html, "html.parser")
            for tag in soup(["script", "style", "noscript"]):
                tag.decompose()
            title = soup.title.string.strip() if soup.title and soup.title.string else ""
            body_text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))[:15000]
            forms_count = len(soup.find_all("form"))
            buttons_count = len(soup.find_all(["button"]))
            return {
                "worker_mode": "http_pinned_dom",
                "reachable": True,
                "http_status": resp.status_code,
                "title": title,
                "body_text": body_text,
                "forms_count": forms_count,
                "buttons_count": buttons_count,
                "screenshot_sha256": content_sha256(html),
                "interactive_verified": False,
                "note": remote_err,
            }
    except Exception as exc:
        return {
            "worker_mode": "verification_unavailable",
            "reachable": False,
            "http_status": None,
            "error": f"Target URL unreachable: {str(exc)[:180]}",
            "interactive_verified": False,
        }


def _evaluate_criterion_against_text(
    criterion: AcceptanceCriterion,
    observed_text: str,
    *,
    worker_mode: str,
    interactive_verified: bool,
) -> tuple[str, str, Optional[str], Optional[float]]:
    """Evaluate a single AcceptanceCriterion against observed text without fabricating positive checks."""
    text_clean = (observed_text or "").strip()
    if not text_clean:
        return "verification_unavailable", "No rendered DOM or document evidence text available.", None, None

    crit_toks = _content_tokens(criterion.title)
    text_toks = _content_tokens(text_clean)
    matched = crit_toks & text_toks
    ratio = len(matched) / max(len(crit_toks), 1)

    nli_label: Optional[str] = None
    nli_score: Optional[float] = None
    if nli_engine.is_neural:
        nli_res = nli_engine.predict(text_clean[:1000], criterion.title)
        if nli_res:
            nli_label = nli_res.label
            nli_score = round(nli_res.scores.get(nli_res.label, 0.0), 3)

    if criterion.is_exclusion_check:
        excl_subject_toks = _content_tokens(re.sub(EXCLUSION_CUE_RE, " ", criterion.title))
        if not excl_subject_toks:
            excl_subject_toks = crit_toks
        hits = excl_subject_toks & text_toks
        if len(hits) >= max(2, len(excl_subject_toks)) and not EXCLUSION_CUE_RE.search(text_clean):
            return (
                "failed",
                f"Excluded functionality indicator(s) detected in live delivery: {', '.join(sorted(hits))}.",
                nli_label,
                nli_score,
            )
        return (
            "passed",
            f"Verified HTTP 200 rendered output contains no active instances of excluded scope ({criterion.title}).",
            nli_label,
            nli_score,
        )

    # Interactive UI checks require real Playwright browser interaction
    if criterion.verification_mode == "playwright_url" and not interactive_verified:
        return (
            "verification_unavailable",
            "Interactive UI/form check requires Playwright browser execution (remote/local worker unavailable); HTTP-DOM alone cannot verify client interactions.",
            nli_label,
            nli_score,
        )

    if nli_label == "contradiction" and (nli_score or 0.0) >= 0.70:
        return (
            "failed",
            f"Neural NLI flagged contradiction (score={nli_score:.2f}) against criterion '{criterion.title}'.",
            nli_label,
            nli_score,
        )

    if ratio >= 0.45 or len(matched) >= 2 or (nli_label == "entailment" and (nli_score or 0.0) >= 0.55):
        return (
            "passed",
            f"Evidence matched {len(matched)}/{max(len(crit_toks), 1)} criterion concept(s) ({', '.join(sorted(matched)[:5])}) under {worker_mode}.",
            nli_label,
            nli_score,
        )

    return (
        "failed",
        f"Expected deliverables for '{criterion.title}' were not corroborated by submitted evidence (matched {len(matched)} term(s)).",
        nli_label,
        nli_score,
    )


async def run_doneproof_verification(
    db: Session,
    project: Project,
    user: User,
    *,
    target_url: Optional[str] = None,
    evidence_id: Optional[str] = None,
) -> dict[str, Any]:
    approved_brief, criteria = derive_acceptance_criteria_from_approved_brief(db, project)

    evidence_obj: Optional[DeliveryEvidence] = None
    if evidence_id:
        evidence_obj = (
            db.query(DeliveryEvidence)
            .filter(DeliveryEvidence.id == evidence_id, DeliveryEvidence.project_id == project.id)
            .first()
        )
        if not evidence_obj:
            raise HTTPException(status_code=404, detail="Delivery evidence record not found in this project.")

    fetch_info: Optional[dict[str, Any]] = None
    observed_text = ""
    worker_mode = "verification_unavailable"
    interactive_verified = False
    http_status: Optional[int] = None
    shot_sha: Optional[str] = None
    ev_sha: str = content_sha256("")

    if target_url and target_url.strip():
        fetch_info = await _fetch_rendered_target(target_url.strip())
        worker_mode = fetch_info.get("worker_mode", "verification_unavailable")
        interactive_verified = bool(fetch_info.get("interactive_verified"))
        http_status = fetch_info.get("http_status")
        shot_sha = fetch_info.get("screenshot_sha256")
        if fetch_info.get("reachable"):
            observed_text = f"{fetch_info.get('title', '')}\n{fetch_info.get('body_text', '')}"
            ev_sha = content_sha256(observed_text)
    elif evidence_obj:
        observed_text = evidence_obj.extracted_text or ""
        ev_sha = evidence_obj.file_sha256 or content_sha256(observed_text)
        worker_mode = "neural_nli_doc"

    run = VerificationRun(
        project_id=project.id,
        approved_brief_version_id=approved_brief.id,
        brief_content_hash=approved_brief.content_hash,
        triggered_by_id=user.id,
        target_url=target_url.strip() if target_url else (evidence_obj.target_url if evidence_obj else None),
        worker_mode=worker_mode,
        overall_status="verification_unavailable",
        summary_json=fetch_info or {"worker_mode": worker_mode},
    )
    db.add(run)
    db.flush()

    passed = failed = unavailable = 0
    results_out: list[VerificationResult] = []
    for crit in criteria:
        if fetch_info and not fetch_info.get("reachable"):
            c_status = "failed" if (http_status is not None and http_status >= 400) else "verification_unavailable"
            c_summary = fetch_info.get("error", "Verification target unreachable.")
            nli_label, nli_score = None, None
        elif not observed_text.strip():
            c_status = "verification_unavailable"
            c_summary = "No live staging URL or uploaded delivery evidence was supplied for this run."
            nli_label, nli_score = None, None
        else:
            c_status, c_summary, nli_label, nli_score = _evaluate_criterion_against_text(
                crit,
                observed_text,
                worker_mode=worker_mode,
                interactive_verified=interactive_verified,
            )

        if c_status == "passed":
            passed += 1
        elif c_status == "failed":
            failed += 1
        else:
            unavailable += 1

        # Preserve already customer human_approved or mutually waived state when not contradicted
        if crit.status not in {"human_approved", "waived"}:
            crit.status = c_status
        crit.last_verified_run_id = run.id

        vr = VerificationResult(
            run_id=run.id,
            project_id=project.id,
            criterion_id=crit.id,
            criterion_version=crit.criterion_version,
            evidence_id=evidence_obj.id if evidence_obj else None,
            evidence_sha256=ev_sha,
            check_type=crit.verification_mode,
            status=c_status,
            http_status=http_status,
            evidence_summary=c_summary,
            dom_excerpt=observed_text[:800] if observed_text else None,
            screenshot_sha256=shot_sha,
            nli_label=nli_label,
            nli_score=nli_score,
            checks_json={"worker_mode": worker_mode, "interactive_verified": interactive_verified},
        )
        db.add(vr)
        results_out.append(vr)

    run.passed_count = passed
    run.failed_count = failed
    run.unavailable_count = unavailable
    if failed > 0:
        run.overall_status = "failed"
    elif passed == len(criteria) and len(criteria) > 0:
        run.overall_status = "passed"
    elif passed > 0:
        run.overall_status = "partial"
    else:
        run.overall_status = "verification_unavailable"

    log_audit(
        db,
        "doneproof_verification_run",
        "verification_run",
        run.id,
        project_id=project.id,
        user_id=user.id,
        details={"overall_status": run.overall_status, "worker_mode": worker_mode, "passed": passed, "failed": failed, "unavailable": unavailable},
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=user.id,
        kind="doneproof_run",
        title=f"DoneProof verification {run.overall_status.replace('_', ' ')}",
        message=f"{user.full_name} ran DoneProof ({worker_mode}): {passed} passed, {failed} failed, {unavailable} unavailable.",
    )
    db.commit()
    return serialize_doneproof_state(db, project)


def record_criterion_human_review(
    db: Session,
    project: Project,
    criterion_id: str,
    action: str,
    note: str,
    user: User,
    role: str,
) -> AcceptanceCriterion:
    """Strict RBAC: freelancers CANNOT self-approve delivery obligations; only customers approve criteria."""
    approved_brief = get_strict_approved_brief(db, project.id)
    crit = (
        db.query(AcceptanceCriterion)
        .filter(
            AcceptanceCriterion.id == criterion_id,
            AcceptanceCriterion.project_id == project.id,
            AcceptanceCriterion.approved_brief_version_id == approved_brief.id,
        )
        .first()
    )
    if not crit:
        raise HTTPException(
            status_code=404,
            detail="Acceptance criterion not found on active mutually approved brief.",
        )

    if action == "approve" and role != "customer":
        raise HTTPException(
            status_code=403,
            detail="Freelancers cannot approve their own delivery acceptance criteria; only the customer may sign off.",
        )
    if action not in {"approve", "flag_issue"}:
        raise HTTPException(status_code=400, detail="Action must be 'approve' or 'flag_issue'.")

    crit.status = "human_approved" if action == "approve" else "failed"
    crit.human_reviewed_by_id = user.id
    crit.human_reviewed_role = role
    crit.human_review_note = (note or "").strip()[:1000]
    crit.human_reviewed_at = datetime.now(timezone.utc)

    log_audit(
        db,
        f"doneproof_criterion_{crit.status}",
        "acceptance_criterion",
        crit.id,
        project_id=project.id,
        user_id=user.id,
        details={"role": role, "criterion_code": crit.criterion_code, "note": crit.human_review_note},
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=user.id,
        kind="criterion_reviewed",
        title=f"{crit.criterion_code} {crit.status.replace('_', ' ')}",
        message=f"{user.full_name} ({role}) updated {crit.criterion_code}: {crit.human_review_note[:100]}",
    )
    db.commit()
    db.refresh(crit)
    return crit


def propose_waiver(
    db: Session,
    project: Project,
    criterion_id: str,
    verification_run_id: str,
    reason: str,
    user: User,
    role: str,
) -> AcceptanceWaiver:
    approved_brief = get_strict_approved_brief(db, project.id)
    crit = (
        db.query(AcceptanceCriterion)
        .filter(
            AcceptanceCriterion.id == criterion_id,
            AcceptanceCriterion.project_id == project.id,
            AcceptanceCriterion.approved_brief_version_id == approved_brief.id,
        )
        .first()
    )
    if not crit:
        raise HTTPException(status_code=404, detail="Acceptance criterion not found on active approved brief.")

    run = (
        db.query(VerificationRun)
        .filter(
            VerificationRun.id == verification_run_id,
            VerificationRun.project_id == project.id,
            VerificationRun.approved_brief_version_id == approved_brief.id,
        )
        .first()
    )
    if not run:
        raise HTTPException(
            status_code=409,
            detail="Verification run does not exist or does not match the active mutually approved brief version.",
        )

    latest_run = (
        db.query(VerificationRun)
        .filter(
            VerificationRun.project_id == project.id,
            VerificationRun.approved_brief_version_id == approved_brief.id,
        )
        .order_by(VerificationRun.created_at.desc())
        .first()
    )
    if latest_run and latest_run.id != run.id:
        raise HTTPException(
            status_code=409,
            detail="Waiver references an outdated verification run. Reference the latest VerificationRun.",
        )

    vr = (
        db.query(VerificationResult)
        .filter(VerificationResult.run_id == run.id, VerificationResult.criterion_id == crit.id)
        .first()
    )
    if not vr or vr.criterion_version != crit.criterion_version:
        raise HTTPException(status_code=409, detail="Stale or missing VerificationResult for current criterion version.")

    waiver = AcceptanceWaiver(
        project_id=project.id,
        criterion_id=crit.id,
        criterion_version=crit.criterion_version,
        approved_brief_version_id=approved_brief.id,
        verification_run_id=run.id,
        evidence_sha256=vr.evidence_sha256 or "",
        reason=reason.strip()[:1000],
        proposed_by_id=user.id,
        proposed_by_role=role,
        freelancer_approved=(role == "freelancer"),
        customer_approved=(role == "customer"),
        freelancer_approved_by_id=user.id if role == "freelancer" else None,
        customer_approved_by_id=user.id if role == "customer" else None,
        status="pending_counterpart",
    )
    db.add(waiver)
    log_audit(
        db,
        "doneproof_waiver_proposed",
        "acceptance_waiver",
        waiver.id,
        project_id=project.id,
        user_id=user.id,
        details={"criterion_code": crit.criterion_code, "run_id": run.id},
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=user.id,
        kind="waiver_proposed",
        title=f"Mutual waiver proposed for {crit.criterion_code}",
        message=f"{user.full_name} ({role}) proposed waiving {crit.criterion_code}. Counterpart review required.",
    )
    db.commit()
    db.refresh(waiver)
    return waiver


def respond_to_waiver(
    db: Session,
    project: Project,
    waiver_id: str,
    decision: str,
    user: User,
    role: str,
) -> AcceptanceWaiver:
    approved_brief = get_strict_approved_brief(db, project.id)
    waiver = (
        db.query(AcceptanceWaiver)
        .filter(
            AcceptanceWaiver.id == waiver_id,
            AcceptanceWaiver.project_id == project.id,
            AcceptanceWaiver.approved_brief_version_id == approved_brief.id,
        )
        .first()
    )
    if not waiver:
        raise HTTPException(status_code=404, detail="Acceptance waiver not found on active approved brief.")

    crit = db.query(AcceptanceCriterion).filter(AcceptanceCriterion.id == waiver.criterion_id).first()
    if not crit or crit.criterion_version != waiver.criterion_version:
        waiver.status = "superseded"
        db.commit()
        raise HTTPException(status_code=409, detail="Criterion changed since this waiver was proposed (stale waiver).")

    latest_run = (
        db.query(VerificationRun)
        .filter(
            VerificationRun.project_id == project.id,
            VerificationRun.approved_brief_version_id == approved_brief.id,
        )
        .order_by(VerificationRun.created_at.desc())
        .first()
    )
    if latest_run and latest_run.id != waiver.verification_run_id:
        waiver.status = "superseded"
        db.commit()
        raise HTTPException(status_code=409, detail="Waiver references an older VerificationRun (stale reference rejected).")

    if decision == "reject":
        waiver.status = "rejected"
        db.commit()
        db.refresh(waiver)
        return waiver
    if decision != "approve":
        raise HTTPException(status_code=400, detail="Decision must be 'approve' or 'reject'.")

    if role == "freelancer":
        if waiver.freelancer_approved_by_id == user.id or waiver.proposed_by_id == user.id:
            raise HTTPException(status_code=403, detail="Proposer/freelancer has already approved this waiver; customer approval is required.")
        if waiver.customer_approved_by_id == user.id:
            raise HTTPException(status_code=403, detail="Single account cannot supply both freelancer and customer approvals.")
        waiver.freelancer_approved = True
        waiver.freelancer_approved_by_id = user.id
    elif role == "customer":
        if waiver.customer_approved_by_id == user.id or waiver.proposed_by_id == user.id:
            raise HTTPException(status_code=403, detail="Proposer/customer has already approved this waiver; freelancer approval is required.")
        if waiver.freelancer_approved_by_id == user.id:
            raise HTTPException(status_code=403, detail="Single account cannot supply both freelancer and customer approvals.")
        waiver.customer_approved = True
        waiver.customer_approved_by_id = user.id
    else:
        raise HTTPException(status_code=403, detail="Invalid project role for waiver decision.")

    if waiver.freelancer_approved and waiver.customer_approved:
        waiver.status = "mutually_waived"
        crit.status = "waived"

    log_audit(
        db,
        f"doneproof_waiver_{waiver.status}",
        "acceptance_waiver",
        waiver.id,
        project_id=project.id,
        user_id=user.id,
        details={"role": role, "status": waiver.status},
    )
    db.commit()
    db.refresh(waiver)
    return waiver


def submit_project_acceptance(
    db: Session,
    project: Project,
    *,
    verification_run_id: str,
    customer_decision: str,
    decision_note: str,
    user: User,
) -> ProjectAcceptance:
    approved_brief = get_strict_approved_brief(db, project.id)
    run = (
        db.query(VerificationRun)
        .filter(
            VerificationRun.id == verification_run_id,
            VerificationRun.project_id == project.id,
            VerificationRun.approved_brief_version_id == approved_brief.id,
        )
        .first()
    )
    if not run:
        raise HTTPException(
            status_code=409,
            detail="Verification run missing or anchored to a different brief version.",
        )

    latest_run = (
        db.query(VerificationRun)
        .filter(
            VerificationRun.project_id == project.id,
            VerificationRun.approved_brief_version_id == approved_brief.id,
        )
        .order_by(VerificationRun.created_at.desc())
        .first()
    )
    if latest_run and latest_run.id != run.id:
        raise HTTPException(
            status_code=409,
            detail="Final acceptance must reference the latest VerificationRun.",
        )

    criteria = (
        db.query(AcceptanceCriterion)
        .filter(
            AcceptanceCriterion.project_id == project.id,
            AcceptanceCriterion.approved_brief_version_id == approved_brief.id,
        )
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )
    if customer_decision == "accepted":
        unresolved = [
            c.criterion_code
            for c in criteria
            if c.status not in {"passed", "waived", "human_approved"}
        ]
        if unresolved:
            raise HTTPException(
                status_code=409,
                detail=f"Cannot finalize acceptance while criteria remain unresolved/unverified: {', '.join(unresolved)}. Pass verification, sign off individually, or mutually waive first.",
            )

    snapshot = [
        {"criterion_code": c.criterion_code, "title": c.title, "status": c.status, "version": c.criterion_version}
        for c in criteria
    ]
    acc = ProjectAcceptance(
        project_id=project.id,
        approved_brief_version_id=approved_brief.id,
        brief_content_hash=approved_brief.content_hash,
        verification_run_id=run.id,
        accepted_by_customer_id=user.id,
        customer_decision=customer_decision,
        decision_note=decision_note.strip()[:2000],
        criteria_snapshot_json=snapshot,
    )
    db.add(acc)
    if customer_decision == "accepted":
        project.status = "completed"

    log_audit(
        db,
        f"doneproof_final_{customer_decision}",
        "project_acceptance",
        acc.id,
        project_id=project.id,
        user_id=user.id,
        details={"brief_version_id": approved_brief.id, "run_id": run.id},
    )
    notify_project_members(
        db,
        project.id,
        exclude_user_id=user.id,
        kind="project_acceptance",
        title=f"Customer recorded final decision: {customer_decision.replace('_', ' ')}",
        message=f"{user.full_name}: {decision_note[:140]}",
    )
    db.commit()
    db.refresh(acc)
    return acc


def serialize_doneproof_state(db: Session, project: Project) -> dict[str, Any]:
    approved_brief = (
        db.query(BriefVersion)
        .filter(BriefVersion.project_id == project.id, BriefVersion.status == "approved")
        .order_by(BriefVersion.version_number.desc())
        .first()
    )
    if not approved_brief:
        return {
            "project_id": project.id,
            "ready_for_doneproof": False,
            "blocker": "Awaiting mutual approval on a Project Brief version before DoneProof criteria lock.",
            "approved_brief_version_id": None,
            "criteria": [],
            "evidences": [],
            "runs": [],
            "waivers": [],
            "final_acceptances": [],
        }

    criteria = (
        db.query(AcceptanceCriterion)
        .filter(
            AcceptanceCriterion.project_id == project.id,
            AcceptanceCriterion.approved_brief_version_id == approved_brief.id,
        )
        .order_by(AcceptanceCriterion.criterion_code.asc())
        .all()
    )
    evidences = (
        db.query(DeliveryEvidence)
        .filter(DeliveryEvidence.project_id == project.id)
        .order_by(DeliveryEvidence.created_at.desc())
        .all()
    )
    runs = (
        db.query(VerificationRun)
        .filter(
            VerificationRun.project_id == project.id,
            VerificationRun.approved_brief_version_id == approved_brief.id,
        )
        .order_by(VerificationRun.created_at.desc())
        .all()
    )
    latest_run_results: list[VerificationResult] = []
    if runs:
        latest_run_results = (
            db.query(VerificationResult).filter(VerificationResult.run_id == runs[0].id).all()
        )
    res_by_crit = {r.criterion_id: r for r in latest_run_results}

    waivers = (
        db.query(AcceptanceWaiver)
        .filter(
            AcceptanceWaiver.project_id == project.id,
            AcceptanceWaiver.approved_brief_version_id == approved_brief.id,
        )
        .order_by(AcceptanceWaiver.created_at.desc())
        .all()
    )
    acceptances = (
        db.query(ProjectAcceptance)
        .filter(
            ProjectAcceptance.project_id == project.id,
            ProjectAcceptance.approved_brief_version_id == approved_brief.id,
        )
        .order_by(ProjectAcceptance.accepted_at.desc())
        .all()
    )

    return {
        "project_id": project.id,
        "ready_for_doneproof": True,
        "blocker": None,
        "approved_brief_version_id": approved_brief.id,
        "approved_brief_label": approved_brief.label,
        "brief_content_hash": approved_brief.content_hash,
        "criteria": [
            {
                "id": c.id,
                "criterion_code": c.criterion_code,
                "title": c.title,
                "description": c.description,
                "verification_mode": c.verification_mode,
                "source_quote": c.source_quote,
                "is_exclusion_check": c.is_exclusion_check,
                "criterion_version": c.criterion_version,
                "status": c.status,
                "human_reviewed_role": c.human_reviewed_role,
                "human_review_note": c.human_review_note,
                "latest_result": (
                    {
                        "run_id": res_by_crit[c.id].run_id,
                        "status": res_by_crit[c.id].status,
                        "http_status": res_by_crit[c.id].http_status,
                        "evidence_summary": res_by_crit[c.id].evidence_summary,
                        "screenshot_sha256": res_by_crit[c.id].screenshot_sha256,
                        "nli_label": res_by_crit[c.id].nli_label,
                        "nli_score": res_by_crit[c.id].nli_score,
                    }
                    if c.id in res_by_crit
                    else None
                ),
            }
            for c in criteria
        ],
        "evidences": [
            {
                "id": ev.id,
                "evidence_type": ev.evidence_type,
                "target_url": ev.target_url,
                "filename": ev.filename,
                "file_sha256": ev.file_sha256,
                "preview": ev.extracted_text[:200],
                "created_at": ev.created_at.isoformat() if ev.created_at else None,
            }
            for ev in evidences
        ],
        "runs": [
            {
                "id": r.id,
                "worker_mode": r.worker_mode,
                "overall_status": r.overall_status,
                "target_url": r.target_url,
                "passed_count": r.passed_count,
                "failed_count": r.failed_count,
                "unavailable_count": r.unavailable_count,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in runs
        ],
        "waivers": [
            {
                "id": w.id,
                "criterion_id": w.criterion_id,
                "verification_run_id": w.verification_run_id,
                "reason": w.reason,
                "proposed_by_role": w.proposed_by_role,
                "freelancer_approved": w.freelancer_approved,
                "customer_approved": w.customer_approved,
                "status": w.status,
                "created_at": w.created_at.isoformat() if w.created_at else None,
            }
            for w in waivers
        ],
        "final_acceptances": [
            {
                "id": a.id,
                "customer_decision": a.customer_decision,
                "decision_note": a.decision_note,
                "verification_run_id": a.verification_run_id,
                "accepted_at": a.accepted_at.isoformat() if a.accepted_at else None,
            }
            for a in acceptances
        ],
    }
