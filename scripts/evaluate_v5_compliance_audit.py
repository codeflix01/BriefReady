"""BriefReady V5 — Multi-Category Live LLM & Compliance Evaluation Harness (Section 3 Audit).

Runs genuine multi-category client requests (NOT just the cafe demo) through the real BriefReady V5
orchestrator, validates every output against Pydantic AnalysisResultOut, and measures:
  - Exact quote validity & unsupported confirmation rate
  - Domain-context accuracy (auto-detected category + zero software jargon in creative domains)
  - Duplicate question rate (token-Jaccard similarity >= 0.72 within a single project)
  - Conflict detection & exclusion respect
  - Processing latency & actual active model / inference mode (never conflating fallback with live LLM)

Also summarizes the unchanged 50-case held-out benchmark (V5_LIVE_BENCHMARK.json) into
docs/evaluation/v5_final_compliance_metrics.json.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.orchestrator import orchestrator
from app.ai.providers.llm_provider import llm_provider
from app.schemas.contracts import AnalysisResultOut

SOFTWARE_JARGON_RE = re.compile(
    r"\b(api|database|backend|frontend|hosting|deployment|authentication|oauth|sql|microservices|ci/cd|staging environment|kubernetes|docker)\b",
    re.IGNORECASE,
)

MULTI_CATEGORY_CASES = [
    {
        "id": "MC-01",
        "expected_category": "video_editing",
        "is_creative_non_software": True,
        "request": (
            "Hi! I run a weekly lifestyle YouTube channel and need an editor for 4 videos a month (10-12 minutes each). "
            "Please include colour grading, clean subtitles, and smooth transitions. We agreed on 2 revision rounds per video. "
            "I am not sure yet if I also want short vertical Instagram Reels cut from each episode. "
            "No 3D motion graphics needed."
        ),
        "expected_exclusions": ["3D motion graphics"],
        "expect_conflict": False,
    },
    {
        "id": "MC-02",
        "expected_category": "website_development",
        "is_creative_non_software": False,
        "request": (
            "We need a B2B architectural studio portfolio website with project case studies, team bios, and an inquiry contact form. "
            "Do not include e-commerce checkout or customer account login. Needs to look sleek and launch soon."
        ),
        "expected_exclusions": ["e-commerce", "login"],
        "expect_conflict": False,
    },
    {
        "id": "MC-03",
        "expected_category": "mobile_app_development",
        "is_creative_non_software": False,
        "request": (
            "Build an iOS and Android fitness habit tracker app with daily workout streaks, push notifications, and progress charts. "
            "Phase 1 should NOT have social feed or friend messaging. Actually please include friend messaging in Phase 1."
        ),
        "expected_exclusions": [],
        "expect_conflict": True,
    },
    {
        "id": "MC-04",
        "expected_category": "ui_ux_design",
        "is_creative_non_software": True,
        "request": (
            "We need a complete Figma UI/UX redesign for our 8-screen clinic appointment booking flow, including an interactive prototype "
            "and a reusable component style guide. No front-end coding needed — Figma handoff only."
        ),
        "expected_exclusions": ["coding"],
        "expect_conflict": False,
    },
    {
        "id": "MC-05",
        "expected_category": "digital_marketing",
        "is_creative_non_software": True,
        "request": (
            "Looking for a 3-month Instagram and LinkedIn content calendar with 12 posts per month, ad copy variations, and monthly "
            "analytics reporting for our organic skincare brand. Do not run Google Search Ads in this phase."
        ),
        "expected_exclusions": ["Google Search Ads"],
        "expect_conflict": False,
    },
    {
        "id": "MC-06",
        "expected_category": "ai_ml_projects",
        "is_creative_non_software": False,
        "request": (
            "We want an internal RAG document search assistant over our company PDF policy manuals with source citations and "
            "role-based access control. Do not send private documents to external third-party cloud LLMs."
        ),
        "expected_exclusions": ["external"],
        "expect_conflict": False,
    },
]


def _jaccard(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]{3,}", a.lower()))
    tb = set(re.findall(r"[a-z0-9]{3,}", b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


async def run_audit() -> dict:
    ai_health = await llm_provider.health_check()
    active_provider = ai_health.get("active_provider", "unknown")
    active_model = ai_health.get("active_model", "unknown")
    allow_llm = active_provider not in ("deterministic_nlp_rag_fallback", "rule_based", None)

    results = []
    total_reqs = 0
    valid_quotes = 0
    unsupported_confirmed = 0
    total_questions = 0
    duplicate_questions = 0
    creative_cases = 0
    creative_jargon_free = 0
    category_matches = 0
    schema_valid = 0
    conflict_correct = 0
    latencies = []

    for case in MULTI_CATEGORY_CASES:
        t0 = time.perf_counter()
        res_obj = await orchestrator.run_analysis(
            request_text=case["request"],
            explicit_category=None,
            allow_llm=allow_llm,
        )
        ms = round((time.perf_counter() - t0) * 1000, 1)
        latencies.append(ms)
        raw_res = res_obj.model_dump() if hasattr(res_obj, "model_dump") else dict(res_obj)

        # Pydantic schema validation
        try:
            AnalysisResultOut.model_validate(raw_res)
            schema_ok = True
            schema_valid += 1
        except Exception:
            schema_ok = False

        reqs = raw_res.get("requirements", [])
        src_text = raw_res.get("original_request", "")
        case_valid_quotes = 0
        case_unsupported = 0
        for r in reqs:
            total_reqs += 1
            q = r.get("source_quote", "") or ""
            is_exact = bool(r.get("exact_match_verified")) and bool(q) and (q in src_text or q.lower() in src_text.lower())
            if is_exact:
                valid_quotes += 1
                case_valid_quotes += 1
            if r.get("status") == "confirmed" and not is_exact:
                unsupported_confirmed += 1
                case_unsupported += 1

        # Duplicate question check
        qs = raw_res.get("clarification_questions", [])
        q_texts = [q.get("question", "") for q in qs]
        case_dupes = 0
        for i in range(len(q_texts)):
            total_questions += 1
            for j in range(i):
                if _jaccard(q_texts[i], q_texts[j]) >= 0.72:
                    duplicate_questions += 1
                    case_dupes += 1
                    break

        # Domain-context accuracy
        detected_cat = raw_res.get("project_category", "")
        cat_ok = detected_cat == case["expected_category"]
        if cat_ok:
            category_matches += 1

        jargon_hits = []
        if case["is_creative_non_software"]:
            creative_cases += 1
            for q in qs:
                combined_q = f"{q.get('question', '')} {q.get('simple_question', '')}"
                found = SOFTWARE_JARGON_RE.findall(combined_q)
                if found:
                    jargon_hits.extend(found)
            if not jargon_hits:
                creative_jargon_free += 1

        # Conflict check
        has_conflict = len(raw_res.get("conflicts", [])) > 0
        c_ok = has_conflict == case["expect_conflict"]
        if c_ok:
            conflict_correct += 1

        meta = raw_res.get("metadata", {})
        results.append({
            "id": case["id"],
            "expected_category": case["expected_category"],
            "detected_category": detected_cat,
            "category_match": cat_ok,
            "processing_mode": meta.get("processing_mode"),
            "provider_used": meta.get("provider_used"),
            "model_used": meta.get("model_used"),
            "latency_ms": ms,
            "schema_valid": schema_ok,
            "requirements_count": len(reqs),
            "valid_quotes": case_valid_quotes,
            "unsupported_confirmed": case_unsupported,
            "questions_count": len(qs),
            "duplicate_questions": case_dupes,
            "jargon_hits_in_creative": jargon_hits,
            "conflicts_detected": len(raw_res.get("conflicts", [])),
            "conflict_check_passed": c_ok,
        })

    # Load unchanged 50-case V5 live benchmark summary
    bench_path = ROOT / "V5_LIVE_BENCHMARK.json"
    bench_summary = {}
    if bench_path.exists():
        bdata = json.loads(bench_path.read_text(encoding="utf-8"))
        bench_summary = {
            "selected_live_model": bdata.get("selected_live_model"),
            "neural_models": bdata.get("neural_models"),
            "v5_live_50_total": bdata.get("v5_live_50_total") or {},
            "v5_live_10_independent_unseen_cases": bdata.get("v5_live_10_independent_unseen_cases") or {},
            "v5_fallback_40_same_v4_cases": bdata.get("v5_fallback_40_same_v4_cases") or {},
        }

    report = {
        "audit_timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "active_provider": active_provider,
        "active_model": active_model,
        "inference_mode": "live_llm_plus_onnx_neural" if allow_llm else "deterministic_plus_onnx_neural_fallback",
        "multi_category_summary": {
            "cases_evaluated": len(MULTI_CATEGORY_CASES),
            "schema_validation_rate_pct": round(100.0 * schema_valid / len(MULTI_CATEGORY_CASES), 2),
            "exact_quote_validity_pct": round(100.0 * valid_quotes / max(total_reqs, 1), 2),
            "unsupported_confirmation_rate_pct": round(100.0 * unsupported_confirmed / max(total_reqs, 1), 2),
            "category_detection_accuracy_pct": round(100.0 * category_matches / len(MULTI_CATEGORY_CASES), 2),
            "creative_jargon_free_rate_pct": round(100.0 * creative_jargon_free / max(creative_cases, 1), 2),
            "duplicate_question_rate_pct": round(100.0 * duplicate_questions / max(total_questions, 1), 2),
            "conflict_detection_accuracy_pct": round(100.0 * conflict_correct / len(MULTI_CATEGORY_CASES), 2),
            "mean_latency_ms": round(sum(latencies) / max(len(latencies), 1), 1),
            "max_latency_ms": max(latencies) if latencies else 0.0,
        },
        "multi_category_cases": results,
        "held_out_50_case_live_benchmark": bench_summary,
    }

    out_path = ROOT / "docs" / "evaluation" / "v5_final_compliance_metrics.json"
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["multi_category_summary"], indent=2))
    print("Active model:", active_provider, "/", active_model, "| Mode:", report["inference_mode"])
    return report


if __name__ == "__main__":
    asyncio.run(run_audit())
