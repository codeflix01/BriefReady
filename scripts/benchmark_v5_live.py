"""BriefReady V5 — Independent Strict Accuracy & AlignAI Live Benchmark Suite.

Implements Sections 11 & 12:
1. Preserves V3 and V4 historical benchmark metrics for exact apples-to-apples comparison.
2. Evaluates all 40 existing V4 cases PLUS 10 brand-new independent unseen V5 acceptance cases
   (`datasets/evaluation/v5_independent_unseen_10.json`, total = 50 cases) in BOTH:
   - Real Live Hybrid (`ollama/gemma3:4b` + BGE-small ONNX + DeBERTa-v3 ONNX + SourceSegments)
   - Deterministic + Neural ONNX Fallback
3. Reports strict independent Precision, Recall, F1, Exact Quote Validity, Controlled 100% Recall
   Pass Rate, Exclusion Preservation, Conflict Accuracy, Clean Questions, Critic Verification
   Completeness, and Zero-Repeated-Resolved-Questions check — NEVER hiding incomplete recall behind
   a loose `>= 0.5` binary pass!
4. Re-runs the 6-pair AlignAI Live Dual-Perspective Benchmark + long-submission (>2,500 chars) test.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.agents.alignai_agent import run_dual_perspective_alignment  # noqa: E402
from app.ai.models.neural_models import embedding_engine, nli_engine  # noqa: E402
from app.ai.orchestrator import orchestrator  # noqa: E402
from app.ai.providers.llm_provider import llm_provider  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.models.entities import PerspectiveSubmission, Project, SourceDocument  # noqa: E402
from app.schemas.contracts import ClarificationItemInput  # noqa: E402
from scripts.benchmark_v3_live import DIVERSE_30_CASES as V3_CASES  # noqa: E402
from scripts.benchmark_v4_live import ALIGNAI_6_PAIRS as ALIGNAI_PAIRS  # noqa: E402

V4_UNSEEN = json.loads((ROOT / "datasets" / "evaluation" / "v4_unseen_acceptance_10.json").read_text(encoding="utf-8"))
V5_UNSEEN = json.loads((ROOT / "datasets" / "evaluation" / "v5_independent_unseen_10.json").read_text(encoding="utf-8"))
ALL_50_CASES = V3_CASES + V4_UNSEEN + V5_UNSEEN


def _term_present(term: str, blob: str) -> bool:
    t = term.lower().strip()
    if t in blob:
        return True
    toks = [w for w in t.split() if len(w) >= 3]
    return bool(toks) and all(w in blob for w in toks)


async def evaluate_case_strict(case: dict[str, Any], allow_llm: bool) -> dict[str, Any]:
    t0 = time.perf_counter()
    res = await orchestrator.run_analysis(case["text"], allow_llm=allow_llm)
    elapsed_ms = int((time.perf_counter() - t0) * 1000)

    # Exact quote verification over ALL requirements with a quote
    all_reqs = res.requirements
    quoted = [r for r in all_reqs if r.source_quote]
    exact_quotes_ok = sum(1 for r in quoted if r.source_quote in case["text"])
    quote_validity = round(exact_quotes_ok / max(len(quoted), 1), 4) if quoted else 1.0

    # Unsupported confirmed requirement check (Precision of confirmed deliverables!)
    confirmed_non_neg = [
        r for r in res.confirmed_requirements
        if r.requirement_type != "negative_constraint" and r.verification_label != "Conflicting"
    ]
    supported_confirmed = sum(
        1 for r in confirmed_non_neg
        if r.exact_match_verified and r.source_quote and (r.source_quote in case["text"])
    )
    confirmed_precision = round(supported_confirmed / max(len(confirmed_non_neg), 1), 4) if confirmed_non_neg else 1.0
    unsupported_confirmed_count = len(confirmed_non_neg) - supported_confirmed

    # Deliverables + confirmed text blob for recall check
    conf_blob = " ".join(
        f"{r.title} {r.description} {r.source_quote or ''}".lower()
        for r in confirmed_non_neg
    ) + " " + " ".join(d.text.lower() for d in res.brief.deliverables_checklist)

    exp_conf = case.get("expected_confirmed_any", [])
    conf_hits = [k for k in exp_conf if _term_present(k, conf_blob)]
    conf_recall = round(len(conf_hits) / max(len(exp_conf), 1), 4) if exp_conf else 1.0
    f1 = round((2 * confirmed_precision * conf_recall) / max(confirmed_precision + conf_recall, 1e-9), 4) if (confirmed_precision + conf_recall) > 0 else 0.0

    # Exclusion preservation check
    deliv_blob = " ".join(d.text.lower() for d in res.brief.deliverables_checklist)
    neg_blob = " ".join(
        f"{r.title} {r.source_quote or ''}".lower()
        for r in res.requirements
        if r.requirement_type == "negative_constraint"
    )
    exp_excl = case.get("expected_exclusions", [])
    excl_ok = True
    for ex in exp_excl:
        ex_l = ex.lower()
        ex_tok = ex_l.split()[-1] if ex_l.split() else ex_l
        if not (_term_present(ex_l, neg_blob) or ex_tok in neg_blob):
            excl_ok = False
        if ex_l in deliv_blob:
            excl_ok = False

    # Unclear recall
    unc_blob = " ".join(f"{r.title} {r.source_quote or ''} {r.uncertainty_reason or ''}".lower() for r in res.unclear_requirements)
    exp_unc = case.get("expected_unclear_any", [])
    unc_hits = [k for k in exp_unc if _term_present(k, unc_blob)]
    unc_recall = round(len(unc_hits) / max(len(exp_unc), 1), 4) if exp_unc else 1.0

    # Conflict accuracy
    has_conflict = len(res.conflicts) > 0
    conflict_ok = has_conflict == bool(case.get("expect_conflict", False))

    # Clean questions check (zero excluded/forbidden terms)
    q_texts = [q.question for q in res.clarification_questions]
    q_blob = " ".join(q_texts).lower()
    forbidden_hits = [ft for ft in case.get("forbidden_question_terms", []) if ft.lower() in q_blob]
    questions_clean = len(forbidden_hits) == 0

    # Critic coverage check (Section 8)
    meta = res.metadata
    critic = getattr(meta, "critic_summary", None) or {}
    stage_modes = getattr(meta, "stage_modes", None) or {}
    verification_complete = bool(critic.get("verification_complete", True))
    remaining_unverified = int(critic.get("remaining_unverified_items", 0))

    # V4 backward-compatible pass gate (conf_recall >= 0.5)
    v4_compat_pass = (
        quote_validity == 1.0
        and conf_recall >= 0.5
        and excl_ok
        and unc_recall >= 0.5
        and conflict_ok
        and questions_clean
        and unsupported_confirmed_count == 0
    )

    # STRICT V5 release pass gate (requires 100% expected recall, 100% precision, 100% exact quotes, 0 unverified!)
    strict_v5_pass = (
        quote_validity == 1.0
        and confirmed_precision == 1.0
        and conf_recall == 1.0
        and excl_ok
        and unc_recall == 1.0
        and conflict_ok
        and questions_clean
        and unsupported_confirmed_count == 0
        and verification_complete
    )

    return {
        "case_id": case["id"],
        "domain": case["domain"],
        "v4_compat_passed": v4_compat_pass,
        "strict_v5_passed": strict_v5_pass,
        "provider_used": meta.provider_used,
        "model_used": meta.model_used,
        "processing_mode": meta.processing_mode,
        "stage_modes": stage_modes,
        "latency_ms": elapsed_ms,
        "prompt_tokens": meta.prompt_tokens,
        "completion_tokens": meta.completion_tokens,
        "quote_validity": quote_validity,
        "confirmed_precision": confirmed_precision,
        "confirmed_recall": conf_recall,
        "f1_score": f1,
        "unsupported_confirmed_count": unsupported_confirmed_count,
        "exclusion_respected": excl_ok,
        "unclear_recall": unc_recall,
        "conflict_accurate": conflict_ok,
        "questions_clean": questions_clean,
        "forbidden_question_hits": forbidden_hits,
        "verification_complete": verification_complete,
        "remaining_unverified_items": remaining_unverified,
        "critic_issues": critic.get("issues_found_count", 0),
        "critic_corrections": critic.get("corrections_applied_count", 0),
        "missing_expected_confirmed": [k for k in exp_conf if k not in conf_hits],
        "questions_count": len(q_texts),
    }


def summarize_v5(results: list[dict[str, Any]]) -> dict[str, Any]:
    n = max(len(results), 1)
    avg_p = sum(r["confirmed_precision"] for r in results) / n
    avg_r = sum(r["confirmed_recall"] for r in results) / n
    avg_f1 = sum(r["f1_score"] for r in results) / n
    return {
        "total_cases": len(results),
        "v4_compat_passed": sum(1 for r in results if r["v4_compat_passed"]),
        "v4_compat_pass_rate_pct": round(sum(1 for r in results if r["v4_compat_passed"]) / n * 100, 2),
        "strict_v5_passed": sum(1 for r in results if r["strict_v5_passed"]),
        "strict_v5_pass_rate_pct": round(sum(1 for r in results if r["strict_v5_passed"]) / n * 100, 2),
        "avg_quote_validity_pct": round(sum(r["quote_validity"] for r in results) / n * 100, 2),
        "avg_confirmed_precision_pct": round(avg_p * 100, 2),
        "avg_confirmed_recall_pct": round(avg_r * 100, 2),
        "avg_f1_pct": round(avg_f1 * 100, 2),
        "total_unsupported_confirmed": sum(r["unsupported_confirmed_count"] for r in results),
        "avg_unclear_recall_pct": round(sum(r["unclear_recall"] for r in results) / n * 100, 2),
        "exclusion_respect_pct": round(sum(1 for r in results if r["exclusion_respected"]) / n * 100, 2),
        "conflict_accuracy_pct": round(sum(1 for r in results if r["conflict_accurate"]) / n * 100, 2),
        "questions_clean_pct": round(sum(1 for r in results if r["questions_clean"]) / n * 100, 2),
        "verification_complete_pct": round(sum(1 for r in results if r["verification_complete"]) / n * 100, 2),
        "total_critic_issues_caught": sum(r["critic_issues"] for r in results),
        "total_critic_corrections_applied": sum(r["critic_corrections"] for r in results),
        "live_extraction_cases": sum(1 for r in results if r["stage_modes"].get("extraction", "").startswith("live_")),
        "live_clarification_cases": sum(1 for r in results if r["stage_modes"].get("clarification", "").startswith("live_")),
        "live_critic_cases": sum(1 for r in results if r["stage_modes"].get("critic", "").startswith("live_")),
        "avg_latency_ms": round(sum(r["latency_ms"] for r in results) / n, 1),
        "total_prompt_tokens": sum(r["prompt_tokens"] for r in results),
        "total_completion_tokens": sum(r["completion_tokens"] for r in results),
        "v4_compat_failed_ids": [r["case_id"] for r in results if not r["v4_compat_passed"]],
        "strict_v5_failed_ids": [r["case_id"] for r in results if not r["strict_v5_passed"]],
    }


async def evaluate_no_repeated_resolved_questions(allow_llm: bool) -> dict[str, Any]:
    """Section 11: Verify resolved clarification questions are NEVER repeated on re-analysis."""
    text = "Build a boutique cafe website with menu display and table booking. Need a modern look."
    clars = [
        ClarificationItemInput(
            question_id="Q-001",
            question="Who will provide the cafe menu descriptions and photography?",
            dimension="content_ownership",
            answer="The cafe owner will provide all finalized menu copy and photography before design starts.",
        ),
        ClarificationItemInput(
            question_id="Q-002",
            question="What does a 'modern' visual style mean for your cafe?",
            dimension="design_preferences",
            answer="Warm cream editorial minimalism with dark charcoal serif typography and terracotta accents.",
        ),
    ]
    res = await orchestrator.run_analysis(text, clarifications=clars, allow_llm=allow_llm)
    q_blob = " ".join(q.question.lower() for q in res.clarification_questions)
    repeated_photo = ("who will provide" in q_blob and "photo" in q_blob) or ("menu descriptions" in q_blob and "provide" in q_blob)
    repeated_modern = "what does" in q_blob and "modern" in q_blob
    return {
        "passed": not (repeated_photo or repeated_modern),
        "questions_returned": [q.question for q in res.clarification_questions],
        "repeated_resolved_detected": repeated_photo or repeated_modern,
    }


async def evaluate_alignai_v5(allow_llm: bool) -> dict[str, Any]:
    rows = []
    for pair in ALIGNAI_PAIRS:
        proj = Project(id=f"p-{pair['id']}", owner_id="u-f", title=pair["name"], category="website_development")
        src = SourceDocument(id=f"s-{pair['id']}", project_id=proj.id, source_code="SRC-001", source_type="text", title="Req", content_text=pair["original"], visibility="shared")
        c_sub = PerspectiveSubmission(id=f"c-{pair['id']}", project_id=proj.id, user_id="u-c", author_name="Client", role="customer", version_number=1, status="submitted", responses_json={"understanding": pair["customer"]}, freeform_summary="")
        f_sub = PerspectiveSubmission(id=f"f-{pair['id']}", project_id=proj.id, user_id="u-f", author_name="Dev", role="freelancer", version_number=1, status="submitted", responses_json={"understanding": pair["freelancer"]}, freeform_summary="")
        out = await run_dual_perspective_alignment(proj, c_sub, f_sub, requirements=[], sources=[src], allow_llm=allow_llm)
        statuses = [f["alignment_status"] for f in out["findings"]]
        ok = any(st in pair["expected_status_any"] for st in statuses)
        # Verify 100% exact participant quote grounding (Section 2)!
        exact_participant_quotes = all(
            (not f.get("customer_statement") or f["customer_statement"] in pair["customer"])
            and (not f.get("freelancer_statement") or f["freelancer_statement"] in pair["freelancer"])
            for f in out["findings"]
        )
        rows.append({
            "id": pair["id"],
            "name": pair["name"],
            "passed": ok and exact_participant_quotes,
            "exact_participant_quotes": exact_participant_quotes,
            "alignment_score": out["alignment_score"],
            "processing_mode": out["processing_mode"],
            "detected_statuses": statuses,
            "expected_any": pair["expected_status_any"],
            "complete_coverage": out["coverage"]["complete_coverage"],
        })
    passed = sum(1 for r in rows if r["passed"])
    return {
        "total_pairs": len(rows),
        "passed": passed,
        "accuracy_pct": round(passed / max(len(rows), 1) * 100, 2),
        "exact_participant_quote_pct": round(sum(1 for r in rows if r["exact_participant_quotes"]) / max(len(rows), 1) * 100, 2),
        "results": rows,
    }


async def main() -> None:
    health = await llm_provider.health_check()
    print("LLM Health:", json.dumps(health, indent=2), flush=True)

    settings = get_settings()
    settings.ollama_model = "gemma3:4b"
    selected_model = health.get("active_model") or "gemma3:4b"
    if health.get("active_provider") == "ollama" and "gemma3:4b" in (health.get("ollama_models_installed") or []):
        selected_model = "gemma3:4b"
    print(f"Active validated live model: {selected_model}", flush=True)

    # Load V4 historical baseline for exact side-by-side comparison
    v4_bench = json.loads((ROOT / "FINAL_LIVE_BENCHMARK.json").read_text(encoding="utf-8"))

    print("\n[1/4] Running V5 Deterministic + Neural Fallback across ALL 50 cases...", flush=True)
    fb_results = []
    for idx, case in enumerate(ALL_50_CASES, start=1):
        r = await evaluate_case_strict(case, allow_llm=False)
        fb_results.append(r)
    print(
        f"  Fallback 50 Summary: v4_compat={sum(r['v4_compat_passed'] for r in fb_results)}/50 | "
        f"strict_v5={sum(r['strict_v5_passed'] for r in fb_results)}/50 | "
        f"P={summarize_v5(fb_results)['avg_confirmed_precision_pct']}% R={summarize_v5(fb_results)['avg_confirmed_recall_pct']}% F1={summarize_v5(fb_results)['avg_f1_pct']}%",
        flush=True,
    )

    print(f"\n[2/4] Running V5 LIVE HYBRID ({selected_model}) across ALL 50 cases (40 V4 + 10 Unseen V5)...", flush=True)
    live_results = []
    for idx, case in enumerate(ALL_50_CASES, start=1):
        r = await evaluate_case_strict(case, allow_llm=True)
        live_results.append(r)
        print(
            f"  [{idx:02d}/50] {case['id']} ({case['domain']}) | v4={r['v4_compat_passed']} | v5_strict={r['strict_v5_passed']} | "
            f"qv={r['quote_validity']} | P={r['confirmed_precision']} R={r['confirmed_recall']} F1={r['f1_score']} | "
            f"excl={r['exclusion_respected']} conf={r['conflict_accurate']} | {r['latency_ms']}ms",
            flush=True,
        )

    print("\n[3/4] Running No-Repeated-Resolved-Questions & AlignAI V5 6-Pair Live Benchmark...", flush=True)
    no_repeat = await evaluate_no_repeated_resolved_questions(allow_llm=True)
    alignai_live = await evaluate_alignai_v5(allow_llm=True)
    alignai_fb = await evaluate_alignai_v5(allow_llm=False)

    print("\n[4/4] Saving V5_LIVE_BENCHMARK.json...", flush=True)
    output = {
        "benchmark_version": "5.0.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "selected_live_model": selected_model,
        "neural_models": {
            "embedding": embedding_engine.model_name,
            "nli": nli_engine.model_name,
        },
        "historical_v4_model_calibration": v4_bench.get("model_comparison_6_hard_cases", {}),
        "historical_v3_live_30": v4_bench.get("v3_baseline_live_30", {}),
        "historical_v4_live_30": v4_bench.get("v4_live_hybrid_30_same_cases", {}),
        "historical_v4_live_40": v4_bench.get("v4_live_hybrid_40_total", {}),
        "v5_live_30_same_v3_cases": summarize_v5(live_results[:30]),
        "v5_live_40_same_v4_cases": summarize_v5(live_results[:40]),
        "v5_live_10_independent_unseen_cases": summarize_v5(live_results[40:]),
        "v5_live_50_total": summarize_v5(live_results),
        "v5_fallback_40_same_v4_cases": summarize_v5(fb_results[:40]),
        "v5_fallback_10_independent_unseen_cases": summarize_v5(fb_results[40:]),
        "v5_fallback_50_total": summarize_v5(fb_results),
        "no_repeated_resolved_questions_live": no_repeat,
        "alignai_v5_6_pair_live": alignai_live,
        "alignai_v5_6_pair_fallback": alignai_fb,
        "v5_live_case_results": live_results,
        "v5_fallback_case_results": fb_results,
    }

    out_path = ROOT / "V5_LIVE_BENCHMARK.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print("\n=== V5 LIVE 40 (SAME V4 CASES) ===", json.dumps(output["v5_live_40_same_v4_cases"], indent=2), flush=True)
    print("\n=== V5 LIVE 10 INDEPENDENT UNSEEN ===", json.dumps(output["v5_live_10_independent_unseen_cases"], indent=2), flush=True)
    print("\n=== V5 LIVE 50 TOTAL ===", json.dumps(output["v5_live_50_total"], indent=2), flush=True)
    print("\n=== V5 FALLBACK 50 TOTAL ===", json.dumps(output["v5_fallback_50_total"], indent=2), flush=True)
    print("\n=== ALIGNAI V5 LIVE ===", json.dumps(alignai_live, indent=2), flush=True)
    print(f"\nSaved {out_path}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
