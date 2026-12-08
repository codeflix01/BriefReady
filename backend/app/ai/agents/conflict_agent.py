"""Agent 6 — V4 Semantic, Causal-Aware & Neural NLI Conflict Detection Agent.

V4 Fixes over V3:
1. Causal Reinforcement Filter (fixes V3-02): Statements like
   "We do not need online payments because users pay at the gym reception" or
   "Payments are not required because customers pay offline" reinforce the SAME exclusion
   and are NEVER misclassified as a contradiction!
2. Exposes `conflicting_req_codes` on detected positive-vs-negative conflicts so `brief_agent.py`
   blocks unresolved contradictory features from entering the Confirmed Deliverables Checklist
   (fixes V3-12).
3. Detects calendar-date & weekday timeline conflicts, conflicting budgets, BGE+NLI semantic
   contradictions across arbitrary domains, clarification reversals, and urgency conflicts.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from app.ai.agents.nlp_category_agent import NLPAnalysis
from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.retrieval.rag_engine import cosine_sim
from app.schemas.contracts import ClarificationItemInput, ConflictOut, RequirementOut

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

OFFLINE_REINFORCEMENT_RE = re.compile(
    r"\b(?:pay\s+at\s+(?:the\s+)?[a-z\s]{2,24}|pay\s+in\s+person|pay\s+offline|cash\s+only|offline\s+only|in[\-\s]person\s+payment|reception|front\s+desk)\b",
    re.IGNORECASE,
)

CAUSAL_LINK_RE = re.compile(r"\b(?:because|since|as\s+users|as\s+customers|so\s+no)\b", re.IGNORECASE)


def _extract_comparable_day(phrase: str) -> tuple[str, int] | None:
    lower = phrase.lower()
    iso_m = re.search(r"(\d{4})-(\d{2})-(\d{2})", lower)
    if iso_m:
        try:
            return ("calendar", datetime(int(iso_m.group(1)), int(iso_m.group(2)), int(iso_m.group(3))).toordinal())
        except ValueError:
            pass

    m1 = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", lower)
    if m1:
        mo = MONTHS.get(m1.group(1), 1)
        dy = int(m1.group(2))
        yr = int(m1.group(3)) if m1.group(3) else 2026
        try:
            return ("calendar", datetime(yr, mo, dy).toordinal())
        except ValueError:
            pass

    m2 = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*(?:\s+(\d{4}))?\b", lower)
    if m2:
        dy = int(m2.group(1))
        mo = MONTHS.get(m2.group(2), 1)
        yr = int(m2.group(3)) if m2.group(3) else 2026
        try:
            return ("calendar", datetime(yr, mo, dy).toordinal())
        except ValueError:
            pass

    offset = 7 if "next " in lower else 0
    for day, idx in WEEKDAYS.items():
        if re.search(rf"\b{day}\b", lower):
            return ("weekday", offset + idx)
    return None


def _is_causal_reinforcement(full_text: str, pos_req: RequirementOut, neg_req: RequirementOut) -> bool:
    """Return True if pos_req is actually an offline/in-person causal explanation of neg_req (NOT a contradiction)."""
    pos_blob = f"{pos_req.title} {pos_req.description} {pos_req.source_quote or ''}"
    neg_blob = f"{neg_req.title} {neg_req.description} {neg_req.source_quote or ''}"

    # If the 'positive' requirement is describing offline/in-person payment while neg excludes online payments
    if OFFLINE_REINFORCEMENT_RE.search(pos_blob) and re.search(r"\b(?:online\s+payment|payment|payments|checkout)\b", neg_blob, re.I):
        return True

    # If both quotes occur in the same causal sentence joined by "because" / "since"
    if pos_req.source_start >= 0 and neg_req.source_start >= 0:
        lo = min(pos_req.source_start, neg_req.source_start)
        hi = max(pos_req.source_end, neg_req.source_end)
        span_between = full_text[lo:hi]
        if len(span_between) < 160 and "." not in span_between and CAUSAL_LINK_RE.search(span_between):
            # Causal link with no adversative "but/however" -> reinforcing explanation!
            if not re.search(r"\b(?:but|however|although|yet)\b", span_between, re.I):
                return True

    return False


def detect_conflicts(
    text: str,
    nlp: NLPAnalysis,
    requirements: list[RequirementOut],
    clarifications: Optional[list[ClarificationItemInput]] = None,
) -> list[ConflictOut]:
    conflicts: list[ConflictOut] = []
    seen_conflict_keys: set[str] = set()
    cid = 1

    def add_conflict(title: str, desc: str, severity: str, quotes: list[str], res_q: str) -> None:
        nonlocal cid
        key = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()[:60]
        if key in seen_conflict_keys:
            return
        seen_conflict_keys.add(key)
        conflicts.append(
            ConflictOut(
                id=f"CONF-{cid:03d}",
                title=title,
                description=desc,
                severity=severity,  # type: ignore[arg-type]
                quotes=quotes,
                resolution_question=res_q,
            )
        )
        cid += 1

    # 1. Timeline Dependency Conflict (weekdays AND calendar dates)
    delivery_dates: list[tuple[str, int, str]] = []
    input_dates: list[tuple[str, int, str]] = []

    for sent in nlp.sentences:
        st = sent["text"]
        lower = st.lower()
        for dt in nlp.dates:
            if dt["start"] >= sent["start"] and dt["end"] <= sent["end"]:
                parsed = _extract_comparable_day(dt["quote"])
                if parsed is None:
                    continue
                kind, rank = parsed
                if re.search(r"\b(?:deliver|launch|complete|finish|go live|ready|deadline|deploy|submit)\b", lower):
                    delivery_dates.append((kind, rank, st))
                if re.search(r"\b(?:provide|send|share|supply|give|hand over|arrive|receive)\b.*\b(?:content|photos|photography|images|copy|assets|text|logo|footage|data|hardware|sensors?|credentials|api\s+keys?|mockups?|wireframes?|designs?|documents?|files?)\b", lower):
                    input_dates.append((kind, rank, st))

    for d_kind, d_rank, d_sent in delivery_dates:
        for i_kind, i_rank, i_sent in input_dates:
            if d_kind == i_kind and i_rank > d_rank:
                add_conflict(
                    title="Timeline dependency conflict (delivery before required input handoff)",
                    desc=f"Delivery is requested earlier ('{d_sent}') than when required client inputs arrive ('{i_sent}').",
                    severity="high",
                    quotes=[d_sent, i_sent],
                    res_q="Which schedule takes precedence: moving the delivery deadline after required inputs arrive, or supplying those inputs earlier?",
                )

    # 2. Multiple conflicting explicit budgets
    budget_numbers: list[tuple[float, str]] = []
    for bg in nlp.budgets:
        nums = re.findall(r"\d[\d,]*(?:\.\d+)?", bg["quote"])
        if nums:
            try:
                val = float(nums[0].replace(",", ""))
                q_low = bg["quote"].lower()
                if "lakh" in q_low:
                    val *= 100000
                elif "k" in q_low:
                    val *= 1000
                budget_numbers.append((val, bg["quote"]))
            except ValueError:
                pass
    if len(budget_numbers) >= 2:
        vals = [v for v, _ in budget_numbers]
        if max(vals) > min(vals) * 1.5:
            add_conflict(
                title="Conflicting budget constraints",
                desc="Multiple distinct budget amounts were stated in the requirements.",
                severity="high",
                quotes=[q for _, q in budget_numbers[:2]],
                res_q="Which stated budget amount is the authoritative cap for this project?",
            )

    # 3. Domain-agnostic Feature-Specific Positive vs Negative scope contradiction (Causal-Aware + BGE + Neural NLI)
    neg_reqs = [r for r in requirements if r.requirement_type == "negative_constraint"]
    pos_reqs = [
        r for r in requirements
        if (
            r.status == "confirmed"
            or (r.exact_match_verified and bool(r.source_quote) and r.semantic_support in {"unsupported", "contradicted"})
        )
        and r.requirement_type not in {"negative_constraint", "timeline", "budget", "responsibility"}
    ]

    # V5 FIX: Feature-specific synonym groups ONLY — never conflate generic "portal" with "public signup"!
    synonym_groups = [
        {"payment", "payments", "checkout", "stripe", "razorpay", "paypal", "billing", "card", "upi"},
        {"login", "account", "accounts", "authentication", "signup", "register", "registration"},
        {"admin", "dashboard", "cms", "panel"},
        {"mobile", "ios", "android", "phone"},
        {"ecommerce", "ordering", "cart", "shop"},
        {"offline", "cloud", "sync", "mqtt"},
    ]

    # V5 FIX: Generic non-feature words MUST NEVER establish a semantic contradiction!
    generic_non_feature_words = {
        "not", "no", "need", "needed", "required", "require", "without", "exclude", "excluded",
        "development", "develop", "developing", "build", "building", "create", "creating",
        "design", "feature", "features", "functionality", "module", "modules", "service",
        "services", "solution", "platform", "tool", "interface", "capability", "implementation",
        "online", "website", "web", "site", "customer", "customers", "client", "clients",
        "users", "user", "member", "members", "project", "app", "application", "system",
        "constraint", "portal", "phase", "scope", "public", "private", "custom", "basic",
        "full", "new", "only", "support", "management", "tracking", "data",
    }

    if neg_reqs and pos_reqs:
        neg_texts = [f"{r.title}. {r.source_quote or ''}" for r in neg_reqs]
        pos_texts = [f"{r.title}. {r.source_quote or ''}" for r in pos_reqs]
        neg_embs = embedding_engine.embed_batch(neg_texts)
        pos_embs = embedding_engine.embed_batch(pos_texts)

        for ni, nr in enumerate(neg_reqs):
            # Match strictly against the actual excluded feature subject (nr.title)
            nr_raw_tokens = set(re.findall(r"[a-z]+", nr.title.lower()))
            nr_feature_tokens = nr_raw_tokens - generic_non_feature_words
            nr_title_low = nr.title.lower()
            nr_is_mobile_app = ("mobile" in nr_raw_tokens and ("app" in nr_raw_tokens or "application" in nr_raw_tokens))
            nr_is_public_signup = bool(re.search(r"\b(?:public|open|self)\b", nr_title_low)) and bool(
                nr_raw_tokens & {"signup", "register", "registration", "account", "accounts"}
            )

            for pi, pr in enumerate(pos_reqs):
                # V4 FIX (V3-02): Never treat a causal offline explanation as contradicting an online exclusion!
                if _is_causal_reinforcement(text, pr, nr):
                    continue
                # Never treat an overlapping/identical span as self-contradiction
                if pr.source_start >= 0 and nr.source_start >= 0:
                    if not (pr.source_end <= nr.source_start or pr.source_start >= nr.source_end):
                        continue

                # V5.1 FIX: Evaluate contradiction strictly on the positive requirement's OWN subject (pr.title)!
                # Only consult pr.source_quote if pr.title has no concrete feature tokens — so an independently
                # valid core deliverable ("Boutique store website") is NEVER invalidated just because the same
                # sentence also mentioned a separate conflicting integration ("with Stripe integration")!
                pr_title_tokens = set(re.findall(r"[a-z]+", pr.title.lower()))
                pr_title_feature_tokens = pr_title_tokens - generic_non_feature_words
                if pr_title_feature_tokens:
                    pr_raw_tokens = pr_title_tokens
                    pr_feature_tokens = pr_title_feature_tokens
                else:
                    pr_quote_short = (pr.source_quote or "") if len(pr.source_quote or "") <= 50 else ""
                    pr_raw_tokens = pr_title_tokens | set(re.findall(r"[a-z]+", pr_quote_short.lower()))
                    pr_feature_tokens = pr_raw_tokens - generic_non_feature_words

                # Guard 1: "No mobile app" must NOT contradict a web dashboard or mobile-friendly website
                if nr_is_mobile_app and not (pr_raw_tokens & {"mobile", "ios", "android"} and (pr_raw_tokens & {"app", "application", "ios", "android"})):
                    continue

                # Guard 2: "No public customer signup" must NOT contradict an internal/B2B role-based portal
                if nr_is_public_signup:
                    pr_blob_low = f"{pr.title} {pr.source_quote or ''}".lower()
                    if re.search(r"\b(?:b2b|vendor|compliance|role[\-\s]based|internal|staff|admin)\b", pr_blob_low) and not re.search(
                        r"\b(?:public\s+signup|customer\s+signup|open\s+registration|self[\-\s]registration)\b", pr_blob_low
                    ):
                        continue

                overlap = nr_feature_tokens & pr_feature_tokens
                syn_hit = any((nr_feature_tokens & grp) and (pr_feature_tokens & grp) for grp in synonym_groups)
                sem_sim = cosine_sim(neg_embs[ni], pos_embs[pi])

                is_contradiction = False
                if overlap or syn_hit:
                    # Confirm not a harmless lexical collision (e.g. "no mobile app" vs "mobile-friendly website")
                    if ("mobile" in (nr_raw_tokens & pr_raw_tokens)) and ("app" in nr_raw_tokens) and ("app" not in pr_raw_tokens):
                        is_contradiction = False
                    else:
                        is_contradiction = True
                elif sem_sim >= 0.72:
                    nli_res = nli_engine.predict(nr.source_quote or nr.title, f"{pr.title} is requested.")
                    if nli_res and nli_res.scores.get("contradiction", 0.0) >= 0.78:
                        is_contradiction = True

                if is_contradiction:
                    # V4 FIX (V3-12): Mark conflicting positive requirement so brief_agent blocks it from Confirmed Deliverables!
                    pr.verification_label = "Conflicting"
                    pr.requires_human_review = True
                    pr.uncertainty_reason = (
                        f"Conflicting requirement: directly contradicts explicit exclusion '{nr.source_quote or nr.title}'."
                    )
                    add_conflict(
                        title=f"Contradictory scope: {pr.title} vs {nr.title}",
                        desc=f"One statement requests '{pr.source_quote}' while another excludes it ('{nr.source_quote}').",
                        severity="high",
                        quotes=[q for q in [pr.source_quote, nr.source_quote] if q],
                        res_q=f"Should '{pr.title}' be included in scope, or excluded as stated in '{nr.source_quote}'?",
                    )

    # 4. Clarification answer contradicting original exclusion
    if clarifications and neg_reqs:
        for clar in clarifications:
            ans = (clar.answer or "").strip()
            if not ans:
                continue
            ans_low = ans.lower()
            if re.search(r"\b(?:actually|add|include|enable|now\s+we\s+need|we\s+want\s+to\s+add|also\s+need)\b", ans_low):
                ans_emb = embedding_engine.embed_one(ans)
                for nr in neg_reqs:
                    nr_text = f"{nr.title}. {nr.source_quote or ''}"
                    if cosine_sim(ans_emb, embedding_engine.embed_one(nr_text)) >= 0.58:
                        nli_res = nli_engine.predict(nr.source_quote or nr.title, ans)
                        if (nli_res and nli_res.scores.get("contradiction", 0.0) >= 0.55) or any(
                            w in ans_low for w in re.findall(r"[a-z]{4,}", nr.title.lower()) if w not in {"required", "constraint", "person", "offline"}
                        ):
                            add_conflict(
                                title=f"Clarification reverses earlier exclusion: {nr.title}",
                                desc=f"A later clarification ('{ans[:120]}') contradicts the earlier exclusion ('{nr.source_quote}').",
                                severity="high",
                                quotes=[nr.source_quote or nr.title, ans[:160]],
                                res_q=f"You previously excluded '{nr.title}', and now requested '{ans[:90]}'. Should we treat this as a formal scope addition?",
                            )

    # 5. Contradictory urgency ("ASAP" + "no rush" / "flexible timeline")
    lower_all = text.lower()
    if re.search(r"\b(?:asap|urgent|immediately|tomorrow|jaldi)\b", lower_all) and re.search(
        r"\b(?:no rush|whenever|no deadline|take your time|flexible timeline)\b", lower_all
    ):
        add_conflict(
            title="Conflicting timeline urgency",
            desc="The request simultaneously expresses urgent delivery ('ASAP'/urgent) and a relaxed/no-rush timeline.",
            severity="medium",
            quotes=["urgent/ASAP", "no rush/flexible"],
            res_q="Is this project urgent with a fixed deadline, or is the schedule flexible?",
        )

    return conflicts
