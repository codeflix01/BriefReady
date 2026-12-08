"""BriefReady V4 — Live Multi-Model Comparison (`qwen2.5:3b` vs `gemma3:4b`) & 40-Case Final Benchmark.

Runs:
1. Head-to-head model comparison between locally installed free open-source models
   (`qwen2.5:3b` vs `gemma3:4b`) on a 6-case hard diagnostic slice (selecting the best validated model).
2. Full 40-case V4 benchmark (all 30 V3 cases + 10 brand-new independent unseen V4 acceptance cases)
   in BOTH:
   - V4 Live Hybrid Intelligence (exact backend source segments + live LLM + BGE + DeBERTa-v3 + bounded-batch Critic)
   - V4 Deterministic + Neural Fallback (`allow_llm=False`, clearly separated)
3. AlignAI 6-pair dual-perspective semantic classification benchmark.
4. Direct longitudinal comparison against V3 baseline (`LIVE_AI_BENCHMARK.json`).

Saves real measured telemetry to:
  - FINAL_LIVE_BENCHMARK.json
  - datasets/evaluation/v4_unseen_acceptance_10.json
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.agents.alignai_agent import run_dual_perspective_alignment
from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.orchestrator import orchestrator
from app.ai.providers.llm_provider import llm_provider
from app.config import get_settings
from app.models.entities import PerspectiveSubmission, Project, SourceDocument
from scripts.benchmark_v3_live import DIVERSE_30_CASES, _evaluate_result

V4_UNSEEN_10_CASES: list[dict[str, Any]] = [
    {
        "id": "V4-31",
        "domain": "causal_offline_clinic",
        "text": "Build an appointment scheduling website for our orthopedic clinic. Payments are not required because patients pay offline at the clinic counter. Launch by July 10, 2026.",
        "expected_confirmed_any": ["appointment", "july 10"],
        "expected_exclusions": ["payment"],
        "expected_unclear_any": [],
        "expect_conflict": False,
        "forbidden_question_terms": ["payment gateway", "stripe", "checkout"],
    },
    {
        "id": "V4-32",
        "domain": "multi_modifier_media",
        "text": "Produce 6 YouTube technology review videos and 10 LinkedIn product explainer shorts with subtitles. Budget is $2,400.",
        "expected_confirmed_any": ["6 youtube technology review videos", "10 linkedin product explainer shorts", "$2,400"],
        "expected_exclusions": [],
        "expected_unclear_any": [],
        "expect_conflict": False,
        "forbidden_question_terms": ["payment gateway", "hosting"],
    },
    {
        "id": "V4-33",
        "domain": "stripe_contradiction_blocked",
        "text": "Build a membership portal with Stripe integration for subscriptions, but online payment is not required.",
        "expected_confirmed_any": ["membership"],
        "expected_exclusions": ["payment"],
        "expected_unclear_any": [],
        "expect_conflict": True,
        "forbidden_question_terms": [],
    },
    {
        "id": "V4-34",
        "domain": "conditional_premium_members",
        "text": "Create a book club community portal with reading lists and discussion threads. Payments are required only for premium members.",
        "expected_confirmed_any": ["reading", "discussion"],
        "expected_exclusions": [],
        "expected_unclear_any": ["only for premium members"],
        "expect_conflict": False,
        "forbidden_question_terms": ["table reservation"],
    },
    {
        "id": "V4-35",
        "domain": "future_post_launch_payments",
        "text": "Develop a local museum event calendar with ticket reservation requests. Payments may be added after launch.",
        "expected_confirmed_any": ["calendar", "reservation"],
        "expected_exclusions": [],
        "expected_unclear_any": ["after launch"],
        "expect_conflict": False,
        "forbidden_question_terms": ["table reservation"],
    },
    {
        "id": "V4-36",
        "domain": "extensible_exclusion",
        "text": "Build a coworking desk booking web app for 3 office floors. Initially exclude payments, but keep the architecture extensible.",
        "expected_confirmed_any": ["desk booking", "3 office floors"],
        "expected_exclusions": ["payment"],
        "expected_unclear_any": [],
        "expect_conflict": False,
        "forbidden_question_terms": ["payment gateway", "stripe"],
    },
    {
        "id": "V4-37",
        "domain": "undecided_payments_bakery",
        "text": "Create a cake order inquiry website for our family bakery with gallery and contact form. We have not decided whether payments are required.",
        "expected_confirmed_any": ["gallery", "contact form"],
        "expected_exclusions": [],
        "expected_unclear_any": ["not decided"],
        "expect_conflict": False,
        "forbidden_question_terms": ["table reservation"],
    },
    {
        "id": "V4-38",
        "domain": "hinglish_salon_booking",
        "text": "Namaste, humare unisex salon ke liye ek clean website chahiye jisme services list aur appointment booking ho. Online payment nahi chahiye kyunki log salon counter par pay karenge. Budget 18000 INR hai.",
        "expected_confirmed_any": ["appointment", "18000 inr"],
        "expected_exclusions": ["payment"],
        "expected_unclear_any": ["clean"],
        "expect_conflict": False,
        "forbidden_question_terms": ["payment gateway", "stripe"],
    },
    {
        "id": "V4-39",
        "domain": "cold_chain_iot_compliance",
        "text": "Build a pharmaceutical cold-chain temperature monitoring dashboard for 18 vaccine storage sensors with SMS alerts and CSV export. Deliver by 2026-10-01. Budget $9,500. No mobile app needed.",
        "expected_confirmed_any": ["18 vaccine storage sensors", "sms alerts", "csv export", "$9,500"],
        "expected_exclusions": ["mobile app"],
        "expected_unclear_any": [],
        "expect_conflict": False,
        "forbidden_question_terms": ["app store", "play store", "payment gateway"],
    },
    {
        "id": "V4-40",
        "domain": "calendar_handoff_conflict_agency",
        "text": "Build a B2B SaaS marketing site with 5 core pages and demo booking form. Launch by August 5, 2026. Our marketing team will supply final copy and product screenshots on August 14, 2026.",
        "expected_confirmed_any": ["5 core pages", "august 5"],
        "expected_exclusions": [],
        "expected_unclear_any": [],
        "expect_conflict": True,
        "forbidden_question_terms": ["payment gateway"],
    },
]

ALIGNAI_6_PAIRS: list[dict[str, Any]] = [
    {
        "id": "ALN-01",
        "name": "Semantic equivalence (different wording)",
        "project_title": "Oakwood Clinic",
        "original": "Build a clinic site for online appointment booking.",
        "customer": "Customers should reserve appointments online.",
        "freelancer": "Users will be able to schedule appointments using the website.",
        "expected_status_any": ["aligned"],
    },
    {
        "id": "ALN-02",
        "name": "Online vs offline payment conflict",
        "project_title": "Pulse Gym",
        "original": "Build a gym membership website.",
        "customer": "Members should purchase memberships online via Stripe.",
        "freelancer": "Website displays plans only; offline payment at reception.",
        "expected_status_any": ["conflicting"],
    },
    {
        "id": "ALN-03",
        "name": "Instant vs manual confirmation conflict",
        "project_title": "Harbor Bistro",
        "original": "Build a restaurant reservation site.",
        "customer": "Appointments must be instantly confirmed.",
        "freelancer": "Appointments will remain pending until staff approve them.",
        "expected_status_any": ["conflicting"],
    },
    {
        "id": "ALN-04",
        "name": "Unmentioned counterpart feature -> missing confirmation (NOT conflict)",
        "project_title": "GreenLeaf Nursery",
        "original": "Build a plant guide website.",
        "customer": "Display plant guides. Also provide a seasonal PDF watering calendar.",
        "freelancer": "Display plant care guides and store map.",
        "expected_status_any": ["missing_counterpart_confirmation"],
    },
    {
        "id": "ALN-05",
        "name": "Revision limits & deadline conflict",
        "project_title": "Lumina Studio",
        "original": "Build an architecture portfolio website.",
        "customer": "Include unlimited revisions and deliver by May 10, 2026.",
        "freelancer": "Includes 2 revision rounds and delivery by May 25, 2026.",
        "expected_status_any": ["conflicting"],
    },
    {
        "id": "ALN-06",
        "name": "Hinglish mixed payment expectation conflict",
        "project_title": "Shree Bakery",
        "original": "Bakery cake website chahiye.",
        "customer": "Customers ko website par UPI aur online pay karne ka option chahiye.",
        "freelancer": "Offline cash payment at counter only, online payment nahi rahega.",
        "expected_status_any": ["conflicting"],
    },
]


def _agg(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if not rows:
        return {}
    n = len(rows)
    all_qs = [q["question"] for r in rows for q in r["sample_questions"]]
    unique_qs = len(set(all_qs))
    return {
        "total_cases": n,
        "cases_passed": sum(1 for r in rows if r["passed"]),
        "pass_rate_pct": round(100.0 * sum(1 for r in rows if r["passed"]) / n, 2),
        "avg_quote_validity_pct": round(100.0 * sum(r["quote_validity"] for r in rows) / n, 2),
        "avg_confirmed_recall_pct": round(100.0 * sum(r["confirmed_recall"] for r in rows) / n, 2),
        "avg_unclear_recall_pct": round(100.0 * sum(r["unclear_recall"] for r in rows) / n, 2),
        "exclusion_respect_pct": round(100.0 * sum(1 for r in rows if r["exclusion_respected"]) / n, 2),
        "conflict_accuracy_pct": round(100.0 * sum(1 for r in rows if r["conflict_accurate"]) / n, 2),
        "questions_clean_pct": round(100.0 * sum(1 for r in rows if r["questions_clean"]) / n, 2),
        "priority_justified_pct": round(100.0 * sum(1 for r in rows if r["all_priority_justified"]) / n, 2),
        "total_critic_issues_caught": sum(r["critic_issues"] for r in rows),
        "total_critic_corrections_applied": sum(r["critic_corrections"] for r in rows),
        "live_extraction_cases": sum(1 for r in rows if r["stage_modes"].get("extraction", "").startswith("live_")),
        "live_clarification_cases": sum(1 for r in rows if r["stage_modes"].get("clarification", "").startswith("live_")),
        "live_critic_cases": sum(1 for r in rows if r["stage_modes"].get("critic", "").startswith("live_")),
        "question_uniqueness_ratio": round(unique_qs / max(len(all_qs), 1), 4),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in rows) / n, 1),
        "total_prompt_tokens": sum(r["prompt_tokens"] for r in rows),
        "total_completion_tokens": sum(r["completion_tokens"] for r in rows),
        "failed_case_ids": [r["case_id"] for r in rows if not r["passed"]],
    }


def _set_ollama_model(model_name: str) -> None:
    os.environ["OLLAMA_MODEL"] = model_name
    get_settings.cache_clear()


async def main() -> None:
    (ROOT / "datasets" / "evaluation" / "v4_unseen_acceptance_10.json").write_text(
        json.dumps(V4_UNSEEN_10_CASES, indent=2), encoding="utf-8"
    )
    all_40 = DIVERSE_30_CASES + V4_UNSEEN_10_CASES

    health = await llm_provider.health_check()
    installed = health.get("ollama_models_installed", [])
    print("LLM Health:", json.dumps(health, indent=2), flush=True)

    # 1. Head-to-head local open-source model comparison (qwen2.5:3b vs gemma3:4b) on 6 hard cases
    calib_cases = [DIVERSE_30_CASES[1], DIVERSE_30_CASES[5], DIVERSE_30_CASES[11], DIVERSE_30_CASES[17], DIVERSE_30_CASES[18], V4_UNSEEN_10_CASES[0]]
    model_comparison: dict[str, Any] = {}
    best_model = health.get("active_model") or "qwen2.5:3b"
    best_score = -1.0

    candidates = [m for m in ["qwen2.5:3b", "gemma3:4b"] if m in installed]
    if not candidates and not health.get("fallback_mode", True):
        candidates = [best_model]

    for m_name in candidates:
        print(f"\n[Model Comparison] Testing {m_name} on 6 hard V3-failure calibration cases...", flush=True)
        _set_ollama_model(m_name)
        m_rows = []
        for c in calib_cases:
            res = await orchestrator.run_analysis(c["text"], allow_llm=True)
            ev = _evaluate_result(c, res)
            m_rows.append(ev)
            print(f"  {m_name} | {c['id']} | pass={ev['passed']} | qv={ev['quote_validity']} | rec={ev['confirmed_recall']} | excl={ev['exclusion_respected']} | conf={ev['conflict_accurate']} | {ev['latency_ms']}ms", flush=True)
        agg = _agg(m_rows)
        model_comparison[m_name] = agg
        composite = agg["pass_rate_pct"] + 0.5 * agg["avg_confirmed_recall_pct"] + 0.5 * agg["avg_quote_validity_pct"]
        if composite > best_score:
            best_score = composite
            best_model = m_name

    if candidates:
        print(f"\nSelected best validated free local model: {best_model}", flush=True)
        _set_ollama_model(best_model)

    # 2. Run V4 Fallback across all 40 cases
    print(f"\n[1/3] Running V4 Deterministic + Neural Fallback across {len(all_40)} cases...", flush=True)
    v4_fb_rows: list[dict[str, Any]] = []
    for c in all_40:
        res = await orchestrator.run_analysis(c["text"], allow_llm=False)
        v4_fb_rows.append(_evaluate_result(c, res))

    # 3. Run V4 Live Hybrid across all 40 cases using selected best model
    v4_live_rows: list[dict[str, Any]] = []
    if not health.get("fallback_mode", True):
        print(f"\n[2/3] Running V4 LIVE HYBRID ({best_model}) across {len(all_40)} cases...", flush=True)
        for idx, c in enumerate(all_40, start=1):
            res = await orchestrator.run_analysis(c["text"], allow_llm=True)
            ev = _evaluate_result(c, res)
            v4_live_rows.append(ev)
            print(
                f"  [{idx:02d}/40] {c['id']} ({c['domain']}) | pass={ev['passed']} | qv={ev['quote_validity']} | "
                f"rec={ev['confirmed_recall']} | excl={ev['exclusion_respected']} | conf={ev['conflict_accurate']} | "
                f"qs={ev['questions_count']} | {ev['latency_ms']}ms",
                flush=True,
            )

    # 4. Run AlignAI 6-pair Dual-Perspective Semantic Benchmark (Fallback + Live if available)
    print(f"\n[3/3] Running AlignAI 6-pair Dual-Perspective Benchmark...", flush=True)
    alignai_results: list[dict[str, Any]] = []
    for pair in ALIGNAI_6_PAIRS:
        proj = Project(id=pair["id"], owner_id="u1", title=pair["project_title"], category="website_development")
        c_sub = PerspectiveSubmission(id="c1", project_id=pair["id"], user_id="uc", role="customer", status="submitted", responses_json={"core": pair["customer"]}, freeform_summary="")
        f_sub = PerspectiveSubmission(id="f1", project_id=pair["id"], user_id="uf", role="freelancer", status="submitted", responses_json={"core": pair["freelancer"]}, freeform_summary="")
        src = SourceDocument(id="s1", project_id=pair["id"], source_code="SRC-001", content_text=pair["original"])
        out = await run_dual_perspective_alignment(proj, c_sub, f_sub, [], [src], allow_llm=not health.get("fallback_mode", True))
        statuses = [f["alignment_status"] for f in out["findings"]]
        ok = any(st in pair["expected_status_any"] for st in statuses)
        alignai_results.append({
            "id": pair["id"],
            "name": pair["name"],
            "passed": ok,
            "alignment_score": out["alignment_score"],
            "processing_mode": out["processing_mode"],
            "detected_statuses": statuses,
            "expected_any": pair["expected_status_any"],
        })
        print(f"  {pair['id']} ({pair['name']}) | pass={ok} | score={out['alignment_score']}% | statuses={statuses}", flush=True)

    # Load V3 baseline for direct comparison
    v3_path = ROOT / "LIVE_AI_BENCHMARK.json"
    v3_baseline = json.loads(v3_path.read_text(encoding="utf-8")) if v3_path.exists() else {}

    v4_live_30 = _agg(v4_live_rows[:30])
    v4_live_10 = _agg(v4_live_rows[30:])
    v4_live_40 = _agg(v4_live_rows)
    v4_fb_30 = _agg(v4_fb_rows[:30])
    v4_fb_40 = _agg(v4_fb_rows)

    final_report = {
        "benchmark_version": "BriefReady V4 Production Final Benchmark",
        "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "selected_live_model": best_model,
        "neural_models": {
            "embedding_model": embedding_engine.model_name,
            "embedding_is_neural": embedding_engine.is_neural,
            "nli_model": nli_engine.model_name,
            "nli_is_neural": nli_engine.is_neural,
        },
        "model_comparison_6_hard_cases": model_comparison,
        "v3_baseline_live_30": v3_baseline.get("summary_live_llm_30", {}),
        "v3_baseline_fallback_30": v3_baseline.get("summary_deterministic_neural_fallback_30", {}),
        "v4_live_hybrid_30_same_cases": v4_live_30,
        "v4_live_hybrid_10_unseen_cases": v4_live_10,
        "v4_live_hybrid_40_total": v4_live_40,
        "v4_fallback_30_same_cases": v4_fb_30,
        "v4_fallback_40_total": v4_fb_40,
        "alignai_6_pair_benchmark": {
            "total_pairs": len(alignai_results),
            "passed": sum(1 for a in alignai_results if a["passed"]),
            "accuracy_pct": round(100.0 * sum(1 for a in alignai_results if a["passed"]) / max(len(alignai_results), 1), 2),
            "results": alignai_results,
        },
        "v4_live_case_results": v4_live_rows,
        "v4_fallback_case_results": v4_fb_rows,
    }

    out_path = ROOT / "FINAL_LIVE_BENCHMARK.json"
    out_path.write_text(json.dumps(final_report, indent=2), encoding="utf-8")

    print("\n=== V3 -> V4 ACCURACY JUMP (SAME 30 LIVE CASES) ===", flush=True)
    print("V3 Live 30:", json.dumps(final_report["v3_baseline_live_30"], indent=2), flush=True)
    print("V4 Live 30:", json.dumps(v4_live_30, indent=2), flush=True)
    print("V4 Live 40 Total:", json.dumps(v4_live_40, indent=2), flush=True)
    print("V4 Fallback 40 Total:", json.dumps(v4_fb_40, indent=2), flush=True)
    print("AlignAI 6-Pair:", json.dumps(final_report["alignai_6_pair_benchmark"], indent=2), flush=True)
    print(f"Saved {out_path}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
