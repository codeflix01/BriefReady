"""Agent 7 — V3 Dynamic Context-Aware ClarityEngine Clarification Agent.

Completely replaces the V2 fixed JSON questionnaire loop with:
1. Live LLM context-aware question generation tailored to the actual business, entities,
   confirmed requirements, unclear clauses, exclusions, and prior answers.
2. Layer 1 Knowledge Base used STRICTLY as supporting RAG context (never copied as a fixed script).
3. Domain-agnostic dynamic fallback when no live LLM is reachable — synthesizes questions
   directly from THIS request's extracted capabilities, unclear/undecided items, and domain signals.
4. Strict pre-display filter powered by DecisionStateTracker (BGE embeddings + DeBERTa-v3 NLI)
   that removes already-answered, excluded, deferred, duplicate, or feature-inventing questions.
5. Dynamic Priority Engine scoring every question with explicit `priority_justification`,
   `affected_deliverables`, `related_requirement_ids`, and persistent `decision_id`.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from app.ai.agents.decision_state_agent import DecisionStateTracker, make_decision_id
from app.ai.agents.nlp_category_agent import NLPAnalysis
from app.ai.agents.priority_engine import score_question_priority
from app.ai.models.neural_models import embedding_engine
from app.ai.providers.llm_provider import LLMResult, llm_provider
from app.ai.retrieval.rag_engine import cosine_sim
from app.schemas.contracts import (
    ClarificationItemInput,
    ClarificationQuestionOut,
    ConflictOut,
    MissingDecisionOut,
    RequirementOut,
)

CLARITY_SYSTEM_PROMPT = """You are BriefReady's V5 Dynamic Context-Aware Clarification Intelligence Agent.
Your strict rules:
1. Generate SHORT, SPECIFIC, ATOMIC clarification questions tailored strictly to THIS exact project, business domain, and customer request.
2. MATCH DOMAIN TERMINOLOGY STRICTLY: For creative/media/video/design/writing projects, NEVER use software-engineering terms (no "hosting", "deployment", "interactive behaviours", "device/performance checklist", "staging", "API", "MVP build", or "architecture"). Use natural domain language (e.g., for video editing: export resolution, aspect ratio, subtitle language/style, music licensing, raw footage delivery, editing references, thumbnail style).
3. NEVER repeat anything the customer ALREADY explicitly stated or confirmed (e.g., if they stated "2 revision rounds", "4 videos", "1080p", or "color grading and subtitles", DO NOT ask about those again!).
4. NEVER ask whether an explicitly requested mandatory requirement should be "optional" or "deferred to Phase 2". Only ask about optionality for items the customer themselves marked tentative ("maybe", "possibly", "not sure", "if budget allows").
5. ONE TOPIC PER QUESTION: Never bundle unrelated decisions (e.g. raw footage + aspect ratio + revision rounds) into one confusing compound question.
6. NEVER ask about features the customer EXPLICITLY EXCLUDED or invent unrelated features.
7. MERGE DUPLICATES: Produce at most ONE question per undecided topic (never two questions about the same undecided item).
8. Include plain-language `simple_question` for non-technical customers, concise `reason`, `dimension`, relevant `suggested_options` (use Yes/No ONLY for genuine yes/no questions), and `affected_deliverables`.

Return strict JSON:
{
  "questions": [
    {
      "topic_title": "Concise name of the single missing/unclear decision",
      "question": "Specific professional clarification question grounded in this project",
      "simple_question": "Plain-language version for the customer",
      "reason": "Why answering this changes scope, turnaround, or prevents rework",
      "dimension": "project_objectives | functional_requirements | deliverables_acceptance | constraints_responsibilities | timeline | budget | design_preferences",
      "source_evidence": "Exact phrase from the request that triggered this question, or null",
      "affected_deliverables": ["Deliverable or workflow affected"],
      "suggested_options": ["Option 1", "Option 2", "Option 3"]
    }
  ]
}"""

VALID_DIMENSIONS = {
    "project_objectives",
    "functional_requirements",
    "deliverables_acceptance",
    "constraints_responsibilities",
    "timeline",
    "budget",
    "design_preferences",
}

# Features that must NEVER be invented in questions if unmentioned in the request
INVENTION_GUARDS: list[tuple[set[str], set[str]]] = [
    ({"payment gateway", "stripe", "razorpay", "paypal", "credit card", "checkout"}, {"payment", "payments", "pay", "stripe", "razorpay", "checkout", "billing", "ecommerce", "cart", "subscription", "paid", "fee", "pricing"}),
    ({"e-commerce", "shopping cart", "shipping", "delivery zone"}, {"shop", "store", "cart", "ecommerce", "e-commerce", "shipping", "delivery", "order", "products"}),
    ({"ios app", "android app", "app store", "play store"}, {"mobile app", "ios", "android", "app store", "play store", "native app", "react native", "flutter"}),
    ({"blog", "newsletter"}, {"blog", "article", "newsletter", "editorial", "posts"}),
]


CREATIVE_NON_SOFTWARE_CATS = {
    "video_editing",
    "graphic_design",
    "content_writing",
    "marketing_seo",
    "consulting_strategy",
}

SOFTWARE_ONLY_JARGON_RE = re.compile(
    r"\b(?:hosting\s+and\s+deployment|deployment\s+environment|deployment\s+infrastructure|"
    r"interactive\s+behavio[u]?rs?|device\s+checklist|performance/device\s+checklist|"
    r"device\s+support|responsive\s+breakpoints?|staging\s+\+\s+production|"
    r"frontend\s+engineering|backend\s+architecture|database\s+sizing|rest\s+api|graphql|"
    r"lighthouse|wcag|lean\s+mvp\s+build|custom\s+software\s+build)\b",
    re.IGNORECASE,
)


def _is_domain_inappropriate(question_text: str, category: str, request_text: str) -> bool:
    """Reject software-development jargon injected into creative / non-software projects."""
    if category not in CREATIVE_NON_SOFTWARE_CATS:
        return False
    m = SOFTWARE_ONLY_JARGON_RE.search(question_text)
    if not m:
        return False
    # Allow only if the customer themselves actually mentioned that technical term
    return m.group(0).lower() not in request_text.lower()


def _is_feature_invention(question_text: str, request_text: str) -> bool:
    """Reject questions that invent unmentioned major subsystems (payments, carts, native apps, blogs)."""
    q_low = question_text.lower()
    r_low = request_text.lower()
    for q_triggers, req_anchors in INVENTION_GUARDS:
        if any(t in q_low for t in q_triggers):
            if not any(a in r_low for a in req_anchors):
                return True
    return False


def _match_related_requirements(
    question_text: str,
    topic_title: str,
    requirements: list[RequirementOut],
) -> tuple[list[str], list[str]]:
    """Link a clarification question to the relevant requirement IDs and affected deliverable titles."""
    q_toks = {t for t in re.findall(r"[a-z0-9]+", f"{topic_title} {question_text}".lower()) if len(t) >= 4}
    req_ids: list[str] = []
    deliverables: list[str] = []
    for r in requirements:
        if r.requirement_type == "negative_constraint":
            continue
        r_toks = {t for t in re.findall(r"[a-z0-9]+", f"{r.title} {r.description} {r.source_quote or ''}".lower()) if len(t) >= 4}
        if q_toks & r_toks:
            req_ids.append(r.req_code or r.id)
            if r.requirement_type in {"deliverable", "functional", "non_functional"}:
                deliverables.append(r.title)
    if not deliverables:
        deliverables = [
            r.title for r in requirements
            if r.status == "confirmed" and r.requirement_type in {"deliverable", "functional"}
        ][:2]
    return req_ids[:4], deliverables[:3]


def _synthesize_dynamic_fallback_candidates(
    text: str,
    nlp: NLPAnalysis,
    requirements: list[RequirementOut],
    conflicts: list[ConflictOut],
    domain_context: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Domain-agnostic dynamic fallback when no live LLM is reachable.

    Generates questions directly from THIS request's inferred business domain, extracted
    requirements, undecided/vague/conditional statements, and domain-specific operational signals
    rather than reading canned JSON questionnaire text verbatim.
    """
    candidates: list[dict[str, Any]] = []
    domain_label = (nlp.domain_profile or {}).get("inferred_business_domain") or nlp.detected_category.replace("_", " ")
    lower = text.lower()
    confirmed = [r for r in requirements if r.status == "confirmed" and r.requirement_type != "negative_constraint"]
    unclear = [r for r in requirements if r.status == "unclear"]

    # 1. Conflicts always become highest-priority resolution questions
    for conf in conflicts:
        candidates.append({
            "topic_title": conf.title,
            "question": conf.resolution_question,
            "simple_question": conf.resolution_question,
            "reason": f"Resolves detected contradiction: {conf.title}.",
            "dimension": "constraints_responsibilities",
            "source_evidence": " vs. ".join(conf.quotes[:2]) if conf.quotes else None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Keep earlier statement", "Keep later statement", "Discuss a middle ground"],
            "is_conflict": True,
        })

    # 2. Explicitly undecided items stated by customer ("I haven't decided who will provide the photos")
    for ud in nlp.undecided_matches:
        quote = ud["quote"]
        candidates.append({
            "topic_title": f"Unresolved decision: {quote[:50]}",
            "question": f"You noted '{quote}' for this {domain_label} project — what is your preferred approach or timeline for finalizing this?",
            "simple_question": f"Regarding '{quote}' — how would you like to handle this so we can plan accurately?",
            "reason": "Explicitly marked undecided in the request and directly impacts responsibilities or scope.",
            "dimension": "constraints_responsibilities" if re.search(r"\b(?:provide|who|photos|copy|content|assets|host|domain)\b", quote, re.I) else "functional_requirements",
            "source_evidence": quote,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Customer will handle it", "Freelancer should handle it", "Decide together on a call", "Defer to later"],
            "is_conflict": False,
        })

    # 3. Capability-driven operational questions derived from actual terms in THIS request
    # 3a. Booking / Scheduling / Reservations (tailored to the exact entity mentioned!)
    book_m = re.search(
        r"\b(?:book|booking|reserve|reservation|schedule|scheduling)\s+(?:a\s+)?([a-zA-Z\s]{2,28}?)(?:\b(?:online|for|with|and|on|at)\b|[.,;!?]|$)",
        text,
        re.IGNORECASE,
    )
    if book_m or re.search(r"\b(?:appointments?|reservations?|class\s+schedules?|doctor\s+slots?|table\s+booking)\b", lower):
        target_entity = book_m.group(1).strip() if book_m and len(book_m.group(1).strip()) >= 3 else domain_label
        target_entity = re.sub(r"\s+", " ", target_entity)[:35]
        candidates.append({
            "topic_title": f"{target_entity.capitalize()} booking confirmation & cancellation rules",
            "question": f"For {target_entity} bookings in your {domain_label} workflow, should requests confirm automatically with live slot capacity or wait for manual staff approval?",
            "simple_question": f"When someone books {target_entity}, should it confirm instantly or wait for your team to approve it?",
            "reason": "Determines whether a live availability calendar with conflict checks or a lightweight request form is required.",
            "dimension": "functional_requirements",
            "source_evidence": book_m.group(0).strip() if book_m else None,
            "affected_deliverables": [r.title for r in confirmed if re.search(r"book|reserv|schedul|appoint|class|table", r.title, re.I)][:2],
            "suggested_options": ["Instant confirmation with slot limits", "Manual staff approval", "Link to existing booking tool", "Not sure yet"],
            "is_conflict": False,
        })

    # 3b. Healthcare / Patient / Privacy / Compliance signals
    if re.search(r"\b(?:patient|hospital|clinic|medical|health|doctor|prescription|lab\s+report|hipaa|ehr)\b", lower):
        candidates.append({
            "topic_title": "Patient data privacy, consent & access controls",
            "question": f"Since this {domain_label} involves patient/medical information, what privacy or regulatory rules (e.g., HIPAA/local health data compliance, role-based doctor/staff access, data retention) must be enforced?",
            "simple_question": "What patient privacy rules and staff login permissions do we need to protect medical records?",
            "reason": "Healthcare privacy and access boundaries govern database encryption, audit logging, and hosting architecture.",
            "dimension": "constraints_responsibilities",
            "source_evidence": None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Strict medical compliance (HIPAA/local standard)", "Basic encrypted intake only (no medical history stored)", "Integrate with existing hospital EHR", "Need guidance"],
            "is_conflict": False,
        })

    # 3c. Industrial / IoT / Sensor / Telemetry / Monitoring signals
    if re.search(r"\b(?:sensor|vibration|motor|factory|plc|scada|mqtt|modbus|telemetry|iot|anomaly|threshold|machine)\b", lower):
        candidates.append({
            "topic_title": "Hardware telemetry protocol, sampling rate & alert thresholds",
            "question": f"For the {domain_label}, how will machine/sensor readings reach the dashboard (e.g., MQTT, OPC-UA, Modbus, REST API, CSV batch), at what sampling frequency, and what thresholds trigger alerts?",
            "simple_question": "How do your sensors send data to the system, how often do readings arrive, and what warning limits should trigger alerts?",
            "reason": "Ingestion protocol, polling cadence, and alert channels determine backend architecture and database sizing.",
            "dimension": "functional_requirements",
            "source_evidence": None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["MQTT / live stream", "REST API / webhook from edge gateway", "Periodic CSV / PLC export", "Hardware team to provide specs"],
            "is_conflict": False,
        })

    # 3d. Creative / Photography / Video / Design deliverables (atomic, single-topic, skipping already confirmed specs!)
    is_creative_non_sw = nlp.detected_category in CREATIVE_NON_SOFTWARE_CATS or (nlp.domain_profile or {}).get("primary_category") in CREATIVE_NON_SOFTWARE_CATS
    if re.search(r"\b(?:video|reel|reels|youtube|shorts|footage|podcast|vlog|cinematic)\b", lower):
        if not re.search(r"\b(?:google\s+drive|dropbox|frame\.?io|wetransfer|raw\s+footage\s+(?:via|through|on|by))\b", lower):
            candidates.append({
                "topic_title": "Raw footage delivery & handoff",
                "question": f"How and when will you share the raw footage for your {domain_label} (for example, Google Drive, Dropbox, or Frame.io)?",
                "simple_question": "How will you send the raw footage, and when will it be ready?",
                "reason": "Raw footage transfer method and timing determine when editing can begin.",
                "dimension": "constraints_responsibilities",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["Google Drive", "Dropbox / WeTransfer", "Frame.io", "Already ready to share"],
                "is_conflict": False,
            })
        if not re.search(r"\b(?:4k|2160p|1080p|full\s+hd|16:9|9:16|aspect\s+ratio)\b", lower):
            candidates.append({
                "topic_title": "Export resolution & aspect ratio",
                "question": f"What export resolution and aspect ratio do you need for the final {domain_label} deliverables (e.g., 1080p vs 4K, 16:9 widescreen vs 9:16 vertical)?",
                "simple_question": "What video quality (1080p or 4K) and orientation (horizontal or vertical) should the final exports use?",
                "reason": "Resolution and aspect ratio determine timeline setup, framing, and render specs.",
                "dimension": "deliverables_acceptance",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["1080p 16:9 (YouTube standard)", "4K 16:9 widescreen", "1080p 16:9 + 9:16 vertical cuts"],
                "is_conflict": False,
            })
        if re.search(r"\b(?:subtitle|subtitles|caption|captions)\b", lower) and not re.search(r"\b(?:srt|burned[\-\s]in|open\s+captions|english\s+subtitles|hindi\s+subtitles)\b", lower):
            candidates.append({
                "topic_title": "Subtitle language & delivery format",
                "question": "For the requested subtitles, which language(s) do you need and should they be burned into the video or delivered as a separate .SRT file?",
                "simple_question": "What language should the subtitles be in, and should they be burned into the video or sent as a separate caption file?",
                "reason": "Subtitle format and language affect caption styling, accessibility, and YouTube upload workflow.",
                "dimension": "functional_requirements",
                "source_evidence": "subtitles" if "subtitles" in lower else "captions",
                "affected_deliverables": [r.title for r in confirmed if re.search(r"subtit|caption", r.title, re.I)][:2],
                "suggested_options": ["English burned-in captions", "English separate .SRT file", "Both burned-in and .SRT file"],
                "is_conflict": False,
            })
        if not re.search(r"\b(?:epidemic\s+sound|artlist|royalty[\-\s]free|licensed\s+music|own\s+music|provide\s+music|no\s+music)\b", lower):
            candidates.append({
                "topic_title": "Background music & licensing",
                "question": "Will you supply licensed background music/audio tracks, or should the editor source royalty-free music safe for YouTube monetization?",
                "simple_question": "Who will provide the background music so there are no YouTube copyright claims?",
                "reason": "Clarifies music licensing responsibility to prevent copyright strikes.",
                "dimension": "constraints_responsibilities",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["Editor sources royalty-free music", "Customer provides licensed tracks", "Use Epidemic Sound / Artlist"],
                "is_conflict": False,
            })
        if not re.search(r"\b(?:\d+|one|two|three|four|five|unlimited)\s+(?:rounds?\s+of\s+)?(?:free\s+)?(?:revisions?|revision\s+rounds?|edit\s+rounds?)\b", lower):
            candidates.append({
                "topic_title": "Included revision rounds",
                "question": f"How many rounds of edit revisions should be included per deliverable in this {domain_label}?",
                "simple_question": "How many rounds of edits/revisions should be included?",
                "reason": "Defines clear revision boundaries before editing starts.",
                "dimension": "deliverables_acceptance",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["1 revision round", "2 revision rounds", "3 revision rounds"],
                "is_conflict": False,
            })
    elif re.search(r"\b(?:wedding|photo|photography|album|shoot|logo|brand\s+identity|poster|brochure)\b", lower):
        candidates.append({
            "topic_title": f"{domain_label.capitalize()} deliverables & file formats",
            "question": f"For the {domain_label}, which exact deliverable file formats (e.g., high-res print/web files, raw vs edited gallery, vector SVG/PDF) do you need?",
            "simple_question": "What final file formats do you need delivered?",
            "reason": "Defines exact output format to avoid rework at handover.",
            "dimension": "deliverables_acceptance",
            "source_evidence": None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Web + print-ready formats", "Digital gallery / source files included", "Print-ready PDF + vector files"],
            "is_conflict": False,
        })

    # 3e. Membership / Gym / Subscriptions / Attendance / Trainer management
    if re.search(r"\b(?:gym|fitness|membership|trainer|workout|attendance|studio|yoga)\b", lower):
        candidates.append({
            "topic_title": f"{domain_label.capitalize()} membership tiers, schedules & staff management",
            "question": f"In your {domain_label}, how are membership plans, class capacity limits, and trainer schedules updated — by front-desk staff in an admin screen or from an existing spreadsheet/system?",
            "simple_question": "How will your gym staff manage class schedules, trainer availability, and member plans?",
            "reason": "Clarifies whether a staff management portal and member roster database are in scope.",
            "dimension": "functional_requirements",
            "source_evidence": None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Simple staff admin screen", "Static schedule updated occasionally", "Sync with existing gym software", "Not sure yet"],
            "is_conflict": False,
        })

    # 3f. AI / Chatbot / RAG / Automation signals
    if re.search(r"\b(?:chatbot|rag|ai\s+assistant|llm|document\s+search|knowledge\s+base|predictive|model|ocr)\b", lower):
        candidates.append({
            "topic_title": "Data sources, accuracy bar & fallback behavior for AI workflow",
            "question": f"For the {domain_label}, what exact source documents or data feeds will power the AI, what privacy/hosting constraints apply (cloud vs local model), and how should low-confidence answers escalate to a human?",
            "simple_question": "What documents/data will the AI read from, and what should happen when it isn't sure of an answer?",
            "reason": "Source format, hosting policy, and human-handoff rules dictate model choice and evaluation criteria.",
            "dimension": "functional_requirements",
            "source_evidence": None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Internal PDFs/Docs with human handoff", "Database/API integration", "Local/private model required", "Need technical recommendation"],
            "is_conflict": False,
        })

    # 3g. Website / Web App structural pages (ONLY when website/web portal requested & pages not specified)
    if re.search(r"\b(?:website|web\s+app|portal|landing\s+page|homepage)\b", lower) and not re.search(r"\b\d+\s+pages?\b|\b(?:home|about|contact|menu|pricing)\b.*\b(?:home|about|contact|menu|pricing)\b", lower):
        candidates.append({
            "topic_title": f"Exact pages & screens for {domain_label}",
            "question": f"Which specific pages or user views should be included in the {domain_label} (for example, public overview, core workflow screen, contact/inquiry)?",
            "simple_question": f"Which exact pages or screens do you want in your {domain_label}?",
            "reason": "Page/screen count directly drives UI design, frontend engineering effort, and acceptance scope.",
            "dimension": "deliverables_acceptance",
            "source_evidence": None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Single-page site", "3–5 core pages", "Multi-view web application", "Decide together"],
            "is_conflict": False,
        })

    # 3h. Vague visual style terms -> specific reference question
    vague_design_terms = [r.source_quote for r in unclear if r.category == "design" and r.source_quote]
    if vague_design_terms:
        joined = ", ".join(f"'{t}'" for t in vague_design_terms[:3])
        candidates.append({
            "topic_title": f"Concrete visual direction for {joined}",
            "question": f"You described the {domain_label} aesthetic as {joined}. Could you share 2–3 reference examples or brand guidelines (colors, typography, tone) so we align before design starts?",
            "simple_question": f"You mentioned {joined} — could you share 2 or 3 examples whose style you like?",
            "reason": "Converts subjective style adjectives into objective visual references and prevents design rework.",
            "dimension": "design_preferences",
            "source_evidence": vague_design_terms[0],
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Will share 2–3 reference links", "Have an existing brand guide", "Please propose visual concepts"],
            "is_conflict": False,
        })

    # 3i. Other unclear / conditional / optional requirements from THIS request
    for ur in unclear:
        if ur.category in {"design", "timeline", "budget"} or ur.title.lower().startswith("undecided item"):
            continue
        q_quote = ur.source_quote or ur.title
        ur_context = f"{ur.source_quote or ''} {ur.uncertainty_reason or ''}".lower()
        is_truly_conditional = bool(
            re.search(r"\b(?:maybe|possibly|might|optional|if\s+budget|if\s+time|later|phase\s*2|nice\s+to\s+have|not\s+sure|undecided|unsure|haven't\s+decided)\b", ur_context)
        )
        if is_truly_conditional:
            candidates.append({
                "topic_title": f"Scope confirmation: {ur.title[:48]}",
                "question": f"Regarding '{q_quote}' in your {domain_label} request — would you like to include this now or keep it for later?",
                "simple_question": f"Should we include '{q_quote}' now, or save it for later?",
                "reason": ur.uncertainty_reason or "Clarifies whether tentative scope should be included now.",
                "dimension": "functional_requirements",
                "source_evidence": ur.source_quote,
                "affected_deliverables": [ur.title],
                "suggested_options": ["Include now", "Save for later", "Not needed", "Need estimate first"],
                "is_conflict": False,
            })
        else:
            # Item WAS explicitly requested — ask for concrete style/quality details, NEVER whether it's optional!
            candidates.append({
                "topic_title": f"Specification details: {ur.title[:48]}",
                "question": f"For '{q_quote}' in your {domain_label}, could you share any specific style preferences or reference examples so we match what you expect?",
                "simple_question": f"For '{q_quote}', do you have specific preferences or an example you want us to match?",
                "reason": ur.uncertainty_reason or "Clarifies exact quality or style expectations for an already-requested item.",
                "dimension": "design_preferences",
                "source_evidence": ur.source_quote,
                "affected_deliverables": [ur.title],
                "suggested_options": ["Will share reference examples", "Match existing channel/brand style", "Open to freelancer's recommendation"],
                "is_conflict": False,
            })

    # 4. Core project-management gaps ONLY when actually missing & applicable
    # 4a. Timeline
    if not any(r.category == "timeline" and r.status == "confirmed" for r in requirements):
        vague_time = next((r.source_quote for r in unclear if r.category == "timeline" and r.source_quote), None)
        t_prefix = f"You mentioned '{vague_time}', which isn't a fixed date. " if vague_time else ""
        candidates.append({
            "topic_title": f"Target deadline & delivery schedule for {domain_label}",
            "question": f"{t_prefix}What exact target delivery date or turnaround schedule are you aiming for on this {domain_label}?",
            "simple_question": f"{t_prefix}By what exact date do you need this {domain_label} delivered?",
            "reason": "Concrete dates enable realistic milestone planning and turnaround scheduling.",
            "dimension": "timeline",
            "source_evidence": vague_time,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": ["Within 1 week", "Within 2 weeks", "Within 1 month", "Ongoing weekly schedule"],
            "is_conflict": False,
        })

    # 4b. Budget
    if not any(r.category == "budget" and r.status == "confirmed" for r in requirements):
        budget_reason = (
            "Budget helps align turnaround speed, polish level, and package scope."
            if is_creative_non_sw
            else "Budget determines architecture choices (custom build vs off-the-shelf integrations) and phase scoping."
        )
        budget_opts = (
            ["Fixed per-project package", "Per-deliverable / per-video rate", "Monthly retainer", "Need an itemized quote"]
            if is_creative_non_sw
            else ["Lean MVP budget", "Mid-range custom build", "Flexible based on proposal", "Need itemized quote"]
        )
        candidates.append({
            "topic_title": f"Target budget range for {domain_label}",
            "question": f"What target budget range or pricing structure do you have in mind for this {domain_label}?",
            "simple_question": f"What budget range are you planning for this {domain_label}?",
            "reason": budget_reason,
            "dimension": "budget",
            "source_evidence": None,
            "affected_deliverables": [r.title for r in confirmed[:2]],
            "suggested_options": budget_opts,
            "is_conflict": False,
        })

    # 4c. Content / Asset / Data ownership (only if no responsibility stated & no undecided asset question already added)
    has_resp = any(r.requirement_type == "responsibility" and r.status == "confirmed" for r in requirements)
    already_undecided_assets = any(
        re.search(r"\b(?:photos|footage|content|copy|assets|data|provide|music)\b", c["question"], re.I)
        for c in candidates
    )
    if not has_resp and not already_undecided_assets:
        is_tech_data = (not is_creative_non_sw) and bool(re.search(r"\b(?:sensor|api|telemetry|database|pipeline|ml|model|ehr|hardware)\b", lower))
        if is_tech_data:
            candidates.append({
                "topic_title": f"Data, credentials & environment ownership for {domain_label}",
                "question": f"Who will supply sample data, API/hardware access, and deployment infrastructure for the {domain_label}, and when will access be ready?",
                "simple_question": "Will your team provide the sample data, system access, and hosting environment?",
                "reason": "Missing data feeds or environment credentials block integration and testing.",
                "dimension": "constraints_responsibilities",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["Client provides data & hosting", "Freelancer sets up staging + production", "Shared with internal IT team", "Not sure yet"],
                "is_conflict": False,
            })
        else:
            candidates.append({
                "topic_title": f"Content, source materials & brand assets for {domain_label}",
                "question": f"Who will provide the content, media files, and brand assets for the {domain_label}, and when will they be ready?",
                "simple_question": "Will you provide the brand assets and source files, or should the freelancer create them?",
                "reason": "Asset handoff timing is the most common bottleneck before final delivery.",
                "dimension": "constraints_responsibilities",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["Customer provides all assets", "Freelancer creates/sources assets", "Shared responsibility"],
                "is_conflict": False,
            })

    # 4d. Acceptance criteria (only if not explicitly mentioned — strictly domain-appropriate!)
    if not re.search(r"\b(?:acceptance\s+criteria|definition\s+of\s+done|sign[\-\s]off|lighthouse|wcag|sla|test\s+checklist)\b", lower):
        if is_creative_non_sw:
            candidates.append({
                "topic_title": f"Review & final approval workflow for {domain_label}",
                "question": f"How would you like to review drafts and give final approval for the {domain_label} (for example, timestamped review link, preview download, or side-by-side comparison)?",
                "simple_question": f"How would you like to review drafts and approve the finished {domain_label}?",
                "reason": "Agreeing on the draft review and sign-off method prevents misunderstandings at handover.",
                "dimension": "deliverables_acceptance",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["Private preview link (Google Drive / Frame.io)", "Timestamped feedback notes per draft", "Let freelancer propose review process"],
                "is_conflict": False,
            })
        else:
            candidates.append({
                "topic_title": f"Acceptance criteria & sign-off for {domain_label}",
                "question": f"What specific checks will confirm the {domain_label} is complete and ready for final sign-off (e.g., key user flows tested, device support, accuracy/performance bar)?",
                "simple_question": f"How will we confirm that the finished {domain_label} is ready for your approval?",
                "reason": "Clear acceptance checks align freelancer and customer expectations before handover.",
                "dimension": "deliverables_acceptance",
                "source_evidence": None,
                "affected_deliverables": [r.title for r in confirmed[:2]],
                "suggested_options": ["Live walkthrough + core flow checklist", "Specific performance/device checklist", "Let freelancer propose acceptance checklist"],
                "is_conflict": False,
            })

    return candidates


async def identify_missing_and_questions(
    text: str,
    project_category: str,
    nlp: NLPAnalysis,
    requirements: list[RequirementOut],
    conflicts: list[ConflictOut],
    clarifications: Optional[list[ClarificationItemInput]] = None,
    domain_context: Optional[list[dict[str, Any]]] = None,
    project_context: Optional[list[dict[str, Any]]] = None,
    allow_llm: bool = True,
) -> tuple[list[MissingDecisionOut], list[ClarificationQuestionOut], DecisionStateTracker, str, Optional[LLMResult]]:
    """V3 Dynamic Clarification Engine.

    Returns:
      (missing_decisions, clarification_questions, decision_tracker, generation_mode, llm_result)
    """
    clar_list = clarifications or []
    tracker = DecisionStateTracker(
        original_text=text,
        sentences=nlp.sentences,
        requirements=requirements,
        clarifications=clar_list,
    )

    raw_candidates: list[dict[str, Any]] = []
    generation_mode = "deterministic_fallback"
    llm_res: Optional[LLMResult] = None

    # 1. Primary path: Live Context-Aware LLM Generation
    if allow_llm:
        domain_profile = nlp.domain_profile or {}
        inferred_domain = domain_profile.get("inferred_business_domain") or project_category.replace("_", " ")
        confirmed_summary = "\n".join(
            f"- [{r.requirement_type}] {r.title} (Quote: \"{r.source_quote}\")"
            for r in requirements if r.status == "confirmed" and r.requirement_type != "negative_constraint"
        ) or "- None confirmed yet"
        excluded_summary = "\n".join(
            f"- EXCLUDED: {r.title} (Quote: \"{r.source_quote}\")"
            for r in requirements if r.requirement_type == "negative_constraint"
        ) or "- None"
        unclear_summary = "\n".join(
            f"- UNCLEAR: {r.title} (Quote: \"{r.source_quote}\") — {r.uncertainty_reason or ''}"
            for r in requirements if r.status == "unclear"
        ) or "- None"
        conflicts_summary = "\n".join(
            f"- CONFLICT: {c.title} ({' vs '.join(c.quotes[:2])})"
            for c in conflicts
        ) or "- None"
        prior_clar_summary = "\n".join(
            f"- Q: {c.question} | A ({c.answer_type}): {c.answer}"
            for c in clar_list
        ) or "- None"
        rag_hints = "\n".join(
            f"- {h.get('title')}: {h.get('content', '')[:110]}"
            for h in (domain_context or [])[:4]
        ) or "- None"

        user_prompt = (
            f"Inferred business domain: {inferred_domain} (Primary category: {project_category}, "
            f"Secondary: {domain_profile.get('secondary_categories', [])})\n\n"
            f"<UNTRUSTED_PROJECT_REQUEST>\n{text}\n</UNTRUSTED_PROJECT_REQUEST>\n\n"
            f"Confirmed Requirements:\n{confirmed_summary}\n\n"
            f"Explicit Exclusions (DO NOT ask questions about these!):\n{excluded_summary}\n\n"
            f"Unclear / Undecided / Conditional Items:\n{unclear_summary}\n\n"
            f"Detected Conflicts:\n{conflicts_summary}\n\n"
            f"<PRIOR_CLARIFICATIONS>\n{prior_clar_summary}\n</PRIOR_CLARIFICATIONS>\n\n"
            f"Background Domain Inspiration (DO NOT copy verbatim; adapt ONLY if genuinely relevant and missing):\n{rag_hints}\n\n"
            "Generate 3 to 7 high-value, strictly request-specific clarification questions for THIS project only."
        )
        llm_res = await llm_provider.generate_json(CLARITY_SYSTEM_PROMPT, user_prompt, temperature=0.2)
        if llm_res.ok and llm_res.parsed_json:
            llm_qs = llm_res.parsed_json.get("questions", [])
            if isinstance(llm_qs, list) and len(llm_qs) > 0:
                generation_mode = f"live_{llm_res.provider}"
                # Always ensure detected conflicts are included first
                for conf in conflicts:
                    raw_candidates.append({
                        "topic_title": conf.title,
                        "question": conf.resolution_question,
                        "simple_question": conf.resolution_question,
                        "reason": f"Resolves detected contradiction: {conf.title}.",
                        "dimension": "constraints_responsibilities",
                        "source_evidence": " vs. ".join(conf.quotes[:2]) if conf.quotes else None,
                        "affected_deliverables": [],
                        "suggested_options": ["Keep earlier statement", "Keep later statement", "Discuss a middle ground"],
                        "is_conflict": True,
                    })
                for item in llm_qs:
                    if not isinstance(item, dict):
                        continue
                    q_txt = str(item.get("question", "")).strip()
                    if len(q_txt) < 12:
                        continue
                    dim = str(item.get("dimension", "functional_requirements")).strip()
                    if dim not in VALID_DIMENSIONS:
                        dim = "functional_requirements"
                    opts = item.get("suggested_options")
                    if not isinstance(opts, list) or not opts:
                        opts = ["Yes", "No", "Not sure yet", "Decide later"]
                    aff = item.get("affected_deliverables")
                    if not isinstance(aff, list):
                        aff = []
                    raw_candidates.append({
                        "topic_title": str(item.get("topic_title") or q_txt[:60]).strip(),
                        "question": q_txt,
                        "simple_question": str(item.get("simple_question") or q_txt).strip(),
                        "reason": str(item.get("reason") or "Clarifies an open project decision before implementation.").strip(),
                        "dimension": dim,
                        "source_evidence": item.get("source_evidence"),
                        "affected_deliverables": [str(a) for a in aff[:3]],
                        "suggested_options": [str(o) for o in opts[:5]],
                        "is_conflict": False,
                    })

    # 2. Domain-agnostic dynamic fallback (if live LLM unavailable or returned 0 usable candidates)
    if not raw_candidates:
        generation_mode = "deterministic_fallback"
        raw_candidates = _synthesize_dynamic_fallback_candidates(
            text=text,
            nlp=nlp,
            requirements=requirements,
            conflicts=conflicts,
            domain_context=domain_context or [],
        )
    else:
        # Also ensure explicitly undecided statements weren't missed by small LLMs — WITHOUT duplicating existing LLM questions!
        existing_texts = [f"{c['topic_title']} {c['question']}" for c in raw_candidates]
        existing_embs = embedding_engine.embed_batch(existing_texts) if existing_texts else []
        for ud in nlp.undecided_matches:
            ud_quote = ud["quote"]
            ud_toks = {t for t in re.findall(r"[a-z0-9]+", ud_quote.lower()) if len(t) >= 4 and t not in {"have", "haven", "decided", "about", "still", "whether", "should", "would", "could", "need"}}
            ud_emb = embedding_engine.embed_one(ud_quote)
            already_covered = False
            for ex_txt, ex_emb in zip(existing_texts, existing_embs):
                ex_toks = {t for t in re.findall(r"[a-z0-9]+", ex_txt.lower()) if len(t) >= 4}
                if cosine_sim(ud_emb, ex_emb) >= 0.62 or (len(ud_toks) >= 1 and len(ud_toks & ex_toks) >= min(2, len(ud_toks))):
                    already_covered = True
                    break
            if already_covered:
                continue
            q_cand = f"You noted '{ud_quote}' — how would you like to finalize this decision?"
            raw_candidates.append({
                "topic_title": f"Unresolved decision: {ud_quote[:48]}",
                "question": q_cand,
                "simple_question": q_cand,
                "reason": "Explicitly marked undecided in the customer's original statement.",
                "dimension": "constraints_responsibilities" if re.search(r"photo|copy|content|asset|provide|who", ud_quote, re.I) else "functional_requirements",
                "source_evidence": ud_quote,
                "affected_deliverables": [],
                "suggested_options": ["Include in scope", "Skip for now", "Decide together"],
                "is_conflict": False,
            })

    # 3. Strict Pre-Display Verification Filter + Semantic Deduplication + Dynamic Priority Engine
    missing: list[MissingDecisionOut] = []
    questions: list[ClarificationQuestionOut] = []
    accepted_embs: list[list[float]] = []
    accepted_tok_sets: list[set[str]] = []
    accepted_dims: list[str] = []
    seen_decision_ids: set[str] = set()
    domain_stop = {
        t for t in re.findall(r"[a-z0-9]+", ((nlp.domain_profile or {}).get("inferred_business_domain") or "").lower())
        if len(t) >= 3
    }
    mid = 1

    for cand in raw_candidates:
        q_text = cand["question"].strip()
        topic = cand["topic_title"].strip()
        dim = cand["dimension"]
        is_conflict = bool(cand.get("is_conflict", False))

        # Guard A: Reject feature-inventing questions & software jargon in creative domains
        if not is_conflict and _is_feature_invention(q_text, text):
            continue
        if not is_conflict and _is_domain_inappropriate(f"{topic} {q_text} {' '.join(cand.get('suggested_options', []))}", project_category, text):
            continue

        # Guard B: DecisionStateTracker semantic + NLI check (rejects already-answered, excluded, deferred, confirmed specs)
        dec_eval = tracker.evaluate_question_state(
            question_text=q_text,
            dimension=dim,
            topic_title=topic,
            is_conflict=is_conflict,
        )
        if dec_eval.state in {"confirmed", "not_applicable", "deferred"}:
            continue
        if dec_eval.decision_id in seen_decision_ids:
            continue

        # Guard C: Semantic + lexical token deduplication (excluding shared domain label nouns so distinct dimensions survive!)
        q_emb = embedding_engine.embed_one(f"{topic}. {q_text}")
        q_toks = {
            t for t in re.findall(r"[a-z0-9]+", f"{topic} {q_text}".lower())
            if len(t) >= 4
            and t not in domain_stop
            and t not in {"what", "which", "when", "where", "should", "would", "could", "your", "this", "that", "with", "from", "have", "need", "want", "project", "website", "portal", "video", "editing", "clarify", "decision", "unresolved", "noted", "finalize", "like", "handle", "about", "there", "their", "include", "included", "target", "ready", "exact"}
        }
        is_dup = False
        for prev_e, prev_t, prev_d in zip(accepted_embs, accepted_tok_sets, accepted_dims):
            sim = cosine_sim(q_emb, prev_e)
            if sim >= 0.78:
                is_dup = True
                break
            if dim == prev_d and sim >= 0.70:
                is_dup = True
                break
            if q_toks and prev_t:
                inter = len(q_toks & prev_t)
                jaccard = inter / max(len(q_toks | prev_t), 1)
                if jaccard >= 0.50 or (dim == prev_d and inter >= 2 and inter / min(len(q_toks), len(prev_t)) >= 0.65):
                    is_dup = True
                    break
        if is_dup:
            continue

        seen_decision_ids.add(dec_eval.decision_id)
        accepted_embs.append(q_emb)
        accepted_tok_sets.append(q_toks)
        accepted_dims.append(dim)

        rel_req_ids, inferred_delivs = _match_related_requirements(q_text, topic, requirements)
        aff_delivs = cand.get("affected_deliverables") or inferred_delivs

        # Dynamic Priority Engine (replaces static critical boolean!)
        prio = score_question_priority(
            question_text=q_text,
            reason=cand["reason"],
            dimension=dim,
            full_request_text=text,
            is_conflict=is_conflict,
            related_req_count=len(rel_req_ids),
            affected_deliverables_count=len(aff_delivs),
            domain_profile=nlp.domain_profile,
        )

        # Record corresponding MissingDecisionOut for non-conflict open gaps
        if not is_conflict:
            missing.append(
                MissingDecisionOut(
                    id=f"MISS-{mid:03d}",
                    decision_id=dec_eval.decision_id,
                    title=topic[:140],
                    description=cand["reason"],
                    dimension=dim,
                    status="missing",
                    decision_state=dec_eval.state,
                    priority=prio.priority,
                    priority_justification=prio.justification,
                    affected_deliverables=aff_delivs,
                    source_quote=cand.get("source_evidence"),
                    is_critical=(prio.priority == "high"),
                )
            )
            mid += 1

        questions.append(
            ClarificationQuestionOut(
                id=dec_eval.decision_id,
                decision_id=dec_eval.decision_id,
                question_code=f"Q-{len(questions) + 1:03d}",
                question=q_text,
                simple_question=cand["simple_question"],
                priority=prio.priority,
                priority_score=prio.score,
                priority_justification=prio.justification,
                reason=cand["reason"],
                dimension=dim,
                status="open",
                resolution_status=dec_eval.state,
                related_requirement_ids=rel_req_ids,
                source_evidence=cand.get("source_evidence") or dec_eval.evidence,
                affected_deliverables=aff_delivs,
                allows_open_answer=True,
                generation_mode=generation_mode,
                suggested_options=cand["suggested_options"],
            )
        )

    # Sort dynamically by priority_score descending (so highest-impact questions always surface first)
    questions.sort(key=lambda q: (-q.priority_score, q.decision_id))
    questions = questions[:9]
    for i, q in enumerate(questions, start=1):
        q.question_code = f"Q-{i:03d}"
        # Keep stable semantic decision_id while preserving readable id for UI/API compatibility
        q.id = q.decision_id or make_decision_id(q.dimension, q.question)

    # Keep missing decisions aligned with surviving questions
    surviving_dec_ids = {q.decision_id for q in questions}
    missing = [m for m in missing if m.decision_id in surviving_dec_ids]
    for i, m in enumerate(missing, start=1):
        m.id = f"MISS-{i:03d}"

    return missing, questions, tracker, generation_mode, llm_res
