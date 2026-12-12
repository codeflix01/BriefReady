"""Agent 2 — V3 NLP, Multilingual & Hybrid Domain Intelligence Agent.

Detects project domain across 11 standard categories PLUS supports hybrid/custom/unseen
business domains (`domain_profile`), segments clauses preserving exact offsets, extracts
dates (including calendar dates & relative dates), budgets (USD/INR/EUR/GBP/lakhs),
negations (including Hinglish), conditionals, responsibilities, undecided statements,
and subjective/vague expressions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.config import get_settings

VAGUE_TERMS: dict[str, str] = {
    "modern": "Subjective visual aesthetic — 'modern' means different layouts, typography, and interactions to different stakeholders.",
    "premium": "Subjective quality expectation — 'premium' requires concrete visual references, polish standards, and brand assets.",
    "simple": "Undefined complexity boundary — 'simple' can mean minimal UI or reduced functional scope.",
    "clean": "Subjective design descriptor — requires reference designs or brand guidelines.",
    "sleek": "Subjective aesthetic term without measurable acceptance criteria.",
    "asap": "Non-specific deadline — 'ASAP' cannot be scheduled or validated against asset delivery dependencies.",
    "soon": "Non-specific timeline — requires an exact target date.",
    "quickly": "Non-specific turnaround expectation — requires an agreed schedule.",
    "urgent": "Urgency stated without an explicit calendar deadline or scope trade-off.",
    "jaldi": "Non-specific Hinglish urgency ('jaldi') — requires an exact target calendar date.",
    "fast": "Undefined performance or delivery target — specify load-time SLA or launch date.",
    "user-friendly": "Unmeasured usability goal — define target user flows and accessibility baseline.",
    "user friendly": "Unmeasured usability goal — define target user flows and accessibility baseline.",
    "intuitive": "Subjective UX term — define key user journeys and acceptance tests.",
    "professional": "Subjective brand tone — requires reference examples.",
    "nice": "Vague aesthetic description without concrete visual direction.",
    "cool": "Subjective aesthetic term without actionable specification.",
    "seamless": "Undefined integration or UX expectation.",
    "scalable": "Undefined scale target — specify expected concurrent users or data volume.",
    "viral": "Uncontrollable marketing outcome — define measurable deliverables instead.",
    "cinematic": "Subjective video style — supply reference links and color/pacing expectations.",
    "eye-catching": "Subjective graphic style — specify visual references and hierarchy.",
    "engaging": "Undefined content/UX metric — clarify target audience and success criteria.",
    "luxury": "Subjective aesthetic — requires palette, typography, and reference assets.",
    "minimalist": "Broad design direction — confirm layout density and examples.",
    "high quality": "Undefined quality bar — specify resolution, testing, or acceptance criteria.",
    "enterprise-grade": "Undefined security/SLA scope — specify compliance, uptime, and RBAC requirements.",
    "best practices": "Unspecified engineering standard — list explicit standards (e.g., WCAG 2.1 AA).",
    "affordable": "Vague budget phrasing — specify an actual numerical budget range.",
    "reasonable budget": "Vague budget phrasing — specify an actual numerical budget range.",
    "sasta": "Vague Hinglish budget phrasing ('sasta') — specify an exact numerical budget range.",
}

NEGATION_PATTERNS = [
    r"\b(?:do not|don't|dont|no need for|not need|not required|don't need|do not need|without|exclude|excluding|never|skip|won't need|no)\s+([a-zA-Z0-9\s\-/]{3,95})",
    r"\b([a-zA-Z0-9\s\-/]{3,45})\s+(?:is\s+not\s+needed|is\s+not\s+required|are\s+not\s+needed|are\s+not\s+required|not\s+needed|not\s+required|nahi\s+chahiye|mat\s+dalna)\b",
]

CONDITIONAL_PATTERNS = [
    r"\b(?:if|depending on|maybe|possibly|might need|could also|if budget allows|if budget permits|if time permits|phase 2|later|nice to have|optional|agar\s+budget)\b[^.!?\n]{0,120}",
]

UNDECIDED_PATTERNS = [
    r"\b(?:haven't\s+decided|have\s+not\s+decided|not\s+decided|not\s+sure|unsure|don't\s+know|haven't\s+finalized|still\s+figuring\s+out|need\s+to\s+decide|undecided|tbd|abhi\s+decide\s+nahi|pata\s+nahi)\b[^.!?\n]{0,120}",
]

DATE_PATTERNS = [
    r"\b(?:deadline|target\s+date|due\s+date|launch\s+date|delivery\s+date)\s*(?:is|:|of|will\s+be)?\s*(?:by\s+)?(?:next\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month|end\s+of\s+(?:this\s+|next\s+)?(?:week|month|quarter|[a-z]+)|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s*,?\s*\d{4})?|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s*\d{4})?|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|\d+\s+(?:days?|weeks?|months?))",
    r"\b(?:by|before|on|until|launch(?:ing)?(?:\s+on|\s+by)?|deliver(?:ed|y)?(?:\s+by)?|ready(?:\s+by)?|send(?:\s+on|\s+by)?|arrive(?:\s+on|\s+by)?|finish(?:ed)?(?:\s+by)?|complete(?:d)?(?:\s+by)?)\s+(?:the\s+end\s+of\s+(?:this\s+|next\s+)?(?:week|month|[a-z]+)|next\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month)|(?:this\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s*,?\s*\d{4})?|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s*\d{4})?|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{2,4}|\d+\s+(?:days?|weeks?|months?))",
    r"\b(?:within|in)\s+\d+\s+(?:business\s+)?(?:days?|weeks?|months?)\b",
    r"\bnext\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month)\b",
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s*\d{4})?\b",
    r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)(?:\s*,?\s*\d{4})?\b",
    r"\b\d{4}-\d{2}-\d{2}\b",
]

BUDGET_PATTERNS = [
    r"(?:\$|USD\s*|EUR\s*|€|£|₹|INR\s*|Rs\.?\s*)\s*\d[\d,]*(?:\.\d{1,2})?(?:\s*[-–to]+\s*(?:\$|USD\s*|EUR\s*|€|£|₹|INR\s*|Rs\.?\s*)?\d[\d,]*(?:\.\d{1,2})?)?(?:\s*(?:k|K|m|M|lakhs?|lakh|crores?))?",
    r"\b\d[\d,]*(?:\.\d{1,2})?\s*(?:INR|USD|EUR|GBP|Rs\.?|rupees?|dollars?|lakhs?|lakh|k\s*(?:usd|inr|rs|dollars?|rupees?))\b",
    r"\bbudget\s+(?:is\s+|of\s+|around\s+|under\s+|max\s+|maximum\s+|up\s+to\s+|hai\s+|capped\s+at\s+)?(?:\$|USD\s*|EUR\s*|€|£|₹|INR\s*|Rs\.?\s*)?\d[\d,\s\.a-zA-Z₹$€£-]{1,35}",
]

RESPONSIBILITY_PATTERNS = [
    r"\b(?:we|i|client|customer|our team)\s+(?:will|can|already|shall)\s+(?:provide|supply|send|share|handle|manage|write|own|give)[^.!?\n]{0,110}",
    r"\b(?:you|freelancer|developer|designer|agency|team)\s+(?:will|should|must|need to|shall)\s+(?:provide|create|write|handle|manage|deploy|host|design|build|set up)[^.!?\n]{0,110}",
    r"\b(?:copy|content|photos|assets|branding|hosting|deployment)\s+(?:will\s+be\s+)?(?:provided|handled|managed|supplied)\s+by\s+(?:the\s+)?(?:client|customer|freelancer|developer|us|you)[^.!?\n]{0,80}",
    r"\b(?:hum|main)\s+[^.!?\n]{0,60}\b(?:denge|bhejenge|provide\s+karenge)\b",
]

REVISION_PATTERNS = [
    r"\b(?:up\s+to\s+|includes?\s+|max(?:imum)?\s+|allow(?:ing)?\s+)?\d+\s+(?:rounds?\s+of\s+|free\s+|included\s+|major\s+)?revisions?\b",
    r"\b(?:revisions?\s*(?:limit|count|included)?\s*(?:is|:)\s*\d+[^.!?\n]{0,40})",
]

ACCEPTANCE_PATTERNS = [
    r"\b(?:acceptance\s+criteria|accepted\s+when|sign[\-\s]?off\s+(?:requires|when|after)|done\s+when)\s*[:\-]?\s*[^.!?\n]{5,140}",
]

HINGLISH_MARKERS = re.compile(
    r"\b(?:chahiye|nahi|banwana|banani|jaldi|paisa|rupay|lakhs?|yaar|bhai|hum|humara|humari|hamara|mein|hai|hain|karna|karwana|denge|bhejenge|bhi|agar|kya|kab|tak)\b",
    re.IGNORECASE,
)


@dataclass
class NLPAnalysis:
    detected_category: str
    category_confidence: float
    category_scores: dict[str, float]
    sentences: list[dict[str, Any]] = field(default_factory=list)
    vague_matches: list[dict[str, Any]] = field(default_factory=list)
    negations: list[dict[str, Any]] = field(default_factory=list)
    conditionals: list[dict[str, Any]] = field(default_factory=list)
    undecided_matches: list[dict[str, Any]] = field(default_factory=list)
    dates: list[dict[str, Any]] = field(default_factory=list)
    budgets: list[dict[str, Any]] = field(default_factory=list)
    responsibilities: list[dict[str, Any]] = field(default_factory=list)
    revisions: list[dict[str, Any]] = field(default_factory=list)
    acceptance_criteria: list[dict[str, Any]] = field(default_factory=list)
    domain_profile: dict[str, Any] = field(default_factory=dict)


def load_knowledge_base() -> dict[str, dict[str, Any]]:
    kb_dir = Path(get_settings().knowledge_base_dir)
    data: dict[str, dict[str, Any]] = {}
    if not kb_dir.exists():
        return data
    for fp in sorted(kb_dir.glob("*.json")):
        try:
            payload = json.loads(fp.read_text(encoding="utf-8"))
            cat = payload.get("category", fp.stem)
            data[cat] = payload
        except Exception:
            continue
    return data


def segment_sentences_with_offsets(text: str) -> list[dict[str, Any]]:
    """Split text into sentences/lines preserving exact character offsets."""
    results: list[dict[str, Any]] = []
    for match in re.finditer(r"[^.!?\n]+(?:[.!?]+|\n|$)", text):
        raw = match.group(0)
        stripped = raw.strip()
        if not stripped:
            continue
        lead_ws = len(raw) - len(raw.lstrip())
        start = match.start() + lead_ws
        end = start + len(stripped)
        results.append({"text": stripped, "start": start, "end": end})
    return results


GENERIC_BARE_DOMAIN_WORDS = {
    "lifestyle", "personal", "business", "company", "startup", "brand", "client",
    "modern", "premium", "simple", "clean", "sleek", "nice", "fast", "good", "new",
    "small", "large", "local", "online", "digital", "creative", "professional",
    "project", "work", "service", "services", "stuff", "thing", "things", "need",
}


def _infer_business_domain(text: str, primary_cat: str) -> str:
    """Dynamically extract a natural, grammatically complete domain phrase from the request."""
    cat_readable = primary_cat.replace("_", " ")
    # Domain-specific crisp phrasing for video/content/creative channels
    yt_m = re.search(
        r"\b(?:for\s+(?:a|an|my|our|the)\s+)?([a-zA-Z0-9&\-\s]{0,25}?youtube\s+(?:channel|videos?|series|editing))\b",
        text,
        re.IGNORECASE,
    )
    if yt_m and primary_cat == "video_editing":
        phrase = re.sub(r"\s+", " ", yt_m.group(1)).strip(" ,.;:!?\"'-")
        if 6 <= len(phrase) <= 55:
            return f"{phrase} editing" if "edit" not in phrase.lower() else phrase

    patterns = [
        r"\b(?:for|building|build|create|creating|need|want|develop|editing|edit)\s+(?:a|an|my|our|the)\s+([a-zA-Z0-9&/\-\s]{3,55}?)(?:\s+(?:where|that|which|with|without|excluding|except|quickly|asap|soon|to|for|in|and|but|so|by|on)\b|[.!?\n,]|$)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            phrase = re.sub(r"\s+", " ", m.group(1)).strip(" ,.;:!?\"'-")
            phrase = re.sub(
                r"^(?:modern|premium|simple|clean|sleek|nice|fast|good|new|small)\s+",
                "",
                phrase,
                flags=re.I,
            ).strip()
            low = phrase.lower()
            words = [w for w in re.findall(r"[a-z0-9]+", low) if w]
            # Reject single bare modifiers like "lifestyle" -> combine with category noun instead!
            if not words or (len(words) == 1 and words[0] in GENERIC_BARE_DOMAIN_WORDS):
                if words and words[0] not in {"project", "work", "thing", "stuff", "need"} and primary_cat != "custom_projects":
                    return f"{words[0]} {cat_readable}"
                continue
            if 4 <= len(phrase) <= 55:
                return phrase
    return cat_readable if primary_cat != "custom_projects" else "project"


def detect_category(text: str, kb: dict[str, dict[str, Any]]) -> tuple[str, float, dict[str, float], dict[str, Any]]:
    lower = text.lower()
    scores: dict[str, float] = {}
    for cat, item in kb.items():
        keywords = item.get("keywords", [])
        score = 0.0
        for kw in keywords:
            pat = r"\b" + re.escape(kw.lower()) + r"\b"
            hits = len(re.findall(pat, lower))
            if hits:
                weight = 2.5 if " " in kw else 1.5
                if kw in {
                    "website", "mobile app", "logo", "video", "ui/ux", "figma",
                    "marketing", "chatbot", "rag", "software", "saas", "consulting",
                    "workshop", "strategy", "audit", "poster", "banner", "blog post",
                    "dashboard", "telemetry", "sensor", "iot", "portal",
                }:
                    weight += 1.5
                score += weight * min(hits, 3)
        scores[cat] = round(score, 2)

    sorted_cats = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_cat = sorted_cats[0][0] if sorted_cats else "custom_projects"
    best_score = sorted_cats[0][1] if sorted_cats else 0.0
    total = sum(scores.values())

    if best_score < 1.5:
        primary_cat = "custom_projects"
        confidence = 0.35
    else:
        primary_cat = best_cat
        confidence = min(0.98, round(0.45 + (best_score / max(total, 1.0)) * 0.5, 2))

    # Secondary categories for hybrid projects (e.g., website + branding + mobile app)
    secondary_cats = [
        c for c, sc in sorted_cats[1:4]
        if sc >= max(2.5, best_score * 0.45) and c != primary_cat
    ]
    is_hybrid = len(secondary_cats) > 0
    detected_langs = ["en"]
    if HINGLISH_MARKERS.search(text):
        detected_langs.append("hinglish")
    if re.search(r"[\u0900-\u097F]", text):
        detected_langs.append("hi")

    profile = {
        "primary_category": primary_cat,
        "secondary_categories": secondary_cats,
        "is_hybrid": is_hybrid,
        "inferred_business_domain": _infer_business_domain(text, primary_cat),
        "detected_languages": detected_langs,
        "is_custom_or_unseen": primary_cat == "custom_projects" or best_score < 3.0,
    }
    return primary_cat, confidence, scores, profile


def analyze_nlp(text: str, explicit_category: Optional[str] = None) -> NLPAnalysis:
    kb = load_knowledge_base()
    detected_cat, conf, cat_scores, domain_profile = detect_category(text, kb)
    clean_explicit = (explicit_category or "").strip()
    if clean_explicit in {"", "auto"} or clean_explicit not in kb:
        final_cat = detected_cat
    elif (
        clean_explicit == "website_development"
        and detected_cat != "website_development"
        and cat_scores.get(detected_cat, 0.0) >= 3.5
        and cat_scores.get("website_development", 0.0) < 1.5
    ):
        # Guard against stale default 'website_development' overriding clear creative/non-web requests!
        final_cat = detected_cat
    else:
        final_cat = clean_explicit
    domain_profile["primary_category"] = final_cat
    domain_profile["inferred_business_domain"] = _infer_business_domain(text, final_cat)

    sentences = segment_sentences_with_offsets(text)

    # Vague / subjective terms (preserving exact character offsets in original text)
    vague_matches: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int]] = set()
    category_vague = set(kb.get(final_cat, {}).get("ambiguity_examples", []))
    all_vague = dict(VAGUE_TERMS)
    for term in category_vague:
        if term.lower() not in all_vague:
            all_vague[term.lower()] = f"Subjective or unmeasured term '{term}' requires concrete acceptance criteria."

    for term, reason in sorted(all_vague.items(), key=lambda kv: -len(kv[0])):
        for m in re.finditer(r"\b" + re.escape(term) + r"\b", text, re.IGNORECASE):
            span = (m.start(), m.end())
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
                continue
            seen_spans.add(span)
            s_idx = m.start()
            e_idx = m.end()
            phrase_match = re.search(
                r"(?:\b[a-zA-Z0-9'-]+\s+){0,2}" + re.escape(m.group(0)) + r"(?:\s+[a-zA-Z0-9'-]+){0,2}",
                text[max(0, s_idx - 25) : min(len(text), e_idx + 25)],
            )
            if phrase_match:
                p_start = max(0, s_idx - 25) + phrase_match.start()
                p_end = max(0, s_idx - 25) + phrase_match.end()
                quote = text[p_start:p_end]
            else:
                p_start, p_end, quote = s_idx, e_idx, m.group(0)
            vague_matches.append(
                {
                    "term": m.group(0),
                    "quote": quote,
                    "start": p_start,
                    "end": p_end,
                    "reason": reason,
                }
            )

    # Negations (including Hinglish & suffix negations, avoiding false matches on "not decided / not sure")
    negations: list[dict[str, Any]] = []
    seen_neg_spans: set[tuple[int, int]] = set()
    for p_idx, pat in enumerate(NEGATION_PATTERNS):
        for m in re.finditer(pat, text, re.IGNORECASE):
            clause = m.group(0).strip().rstrip(",.;!?")
            if re.search(r"\b(?:not\s+decided|not\s+sure|don't\s+know|do\s+not\s+know|not\s+finalized|no\s+rush|no\s+strict\s+deadline)\b", clause, re.I):
                continue
            negated_subject = m.group(1).strip().rstrip(",.;!?")
            if p_idx == 1:
                # Suffix negation ("... but online payment is not required"): take the clause AFTER conjunctions!
                negated_subject = re.split(r"\b(?:and|but|however|also|because|while|although)\b|[,.;!?]", negated_subject)[-1].strip()
                # Tighten clause to start at negated_subject
                sub_rel = clause.lower().rfind(negated_subject.lower())
                if sub_rel > 0:
                    clause = clause[sub_rel:].strip()
            else:
                # Prefix negation ("do not need online payments because users pay at reception"): cut BEFORE conjunctions!
                clause = re.split(r"\b(?:because|since|however|although)\b|[,.;!?]", clause, maxsplit=1)[0].strip()
                negated_subject = re.split(r"\b(?:and|but|however|also|because|since|right now|yet)\b|[,.;!?]", negated_subject, maxsplit=1)[0].strip()
                negated_subject = re.sub(r"^(?:need|want|require|have|include)\s+", "", negated_subject, flags=re.I).strip()
            if len(negated_subject) < 2 or negated_subject.lower() in {"sure", "decided", "know", "yet", "rush", "idea"}:
                continue
            exact_idx = text.lower().find(clause.lower(), max(0, m.start() - 2))
            c_start = exact_idx if exact_idx != -1 else m.start()
            c_end = c_start + len(clause)
            if any(not (c_end <= s[0] or c_start >= s[1]) for s in seen_neg_spans):
                continue
            seen_neg_spans.add((c_start, c_end))
            negations.append(
                {
                    "quote": text[c_start:c_end],
                    "negated_subject": negated_subject,
                    "start": c_start,
                    "end": c_end,
                }
            )

    # Explicitly undecided statements (e.g., "I haven't decided who will provide the photos")
    undecided_matches: list[dict[str, Any]] = []
    for pat in UNDECIDED_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            q = m.group(0).strip().rstrip(",.;")
            if not any(u["start"] == m.start() for u in undecided_matches):
                undecided_matches.append({"quote": q, "start": m.start(), "end": m.start() + len(q)})

    # Conditionals / optional / future features
    conditionals: list[dict[str, Any]] = []
    for pat in CONDITIONAL_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            q = m.group(0).strip().rstrip(",.;")
            if not any(c["start"] == m.start() for c in conditionals):
                conditionals.append({"quote": q, "start": m.start(), "end": m.start() + len(q)})

    # Dates & deadlines (skipping tentative/negated phrases)
    dates: list[dict[str, Any]] = []
    seen_date_spans: set[tuple[int, int]] = set()
    for pat in DATE_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            q = m.group(0).strip()
            span = (m.start(), m.end())
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_date_spans):
                continue
            context_window = text[max(0, m.start() - 35) : min(len(text), m.end() + 20)].lower()
            is_uncertain = bool(
                re.search(
                    r"\b(?:not\s+sure|unsure|haven't\s+decided|not\s+decided|no\s+strict|maybe|probably|approx|roughly|tentative|around)\b",
                    context_window,
                )
            )
            seen_date_spans.add(span)
            dates.append({"quote": q, "start": m.start(), "end": m.end(), "uncertain": is_uncertain})

    # Budgets
    budgets: list[dict[str, Any]] = []
    seen_budget_spans: set[tuple[int, int]] = set()
    for pat in BUDGET_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            raw = m.group(0)
            lead = len(raw) - len(raw.lstrip())
            q = raw.strip().rstrip(",.;:")
            span = (m.start() + lead, m.start() + lead + len(q))
            if not q or any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_budget_spans):
                continue
            seen_budget_spans.add(span)
            budgets.append({"quote": q, "start": span[0], "end": span[1]})

    # Responsibilities (exclude explicitly undecided responsibility clauses like "haven't decided who will provide")
    responsibilities: list[dict[str, Any]] = []
    for pat in RESPONSIBILITY_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            q = m.group(0).strip()
            prefix = text[max(0, m.start() - 30) : m.start()].lower()
            if re.search(r"(?:haven't|not|undecided|unsure|who\s+will)", prefix + " " + q.lower()):
                continue
            responsibilities.append({"quote": q, "start": m.start(), "end": m.start() + len(q)})

    revisions: list[dict[str, Any]] = []
    seen_rev_spans: set[tuple[int, int]] = set()
    for pat in REVISION_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            q = m.group(0).strip().rstrip(",.;")
            span = (m.start(), m.start() + len(q))
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_rev_spans):
                continue
            seen_rev_spans.add(span)
            revisions.append({"quote": q, "start": m.start(), "end": m.start() + len(q)})

    acceptance_criteria: list[dict[str, Any]] = []
    seen_acc_spans: set[tuple[int, int]] = set()
    for pat in ACCEPTANCE_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            q = m.group(0).strip().rstrip(",.;")
            span = (m.start(), m.start() + len(q))
            if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_acc_spans):
                continue
            seen_acc_spans.add(span)
            acceptance_criteria.append({"quote": q, "start": m.start(), "end": m.start() + len(q)})

    return NLPAnalysis(
        detected_category=final_cat,
        category_confidence=conf,
        category_scores=cat_scores,
        sentences=sentences,
        vague_matches=vague_matches,
        negations=negations,
        conditionals=conditionals,
        undecided_matches=undecided_matches,
        dates=dates,
        budgets=budgets,
        responsibilities=responsibilities,
        revisions=revisions,
        acceptance_criteria=acceptance_criteria,
        domain_profile=domain_profile,
    )
