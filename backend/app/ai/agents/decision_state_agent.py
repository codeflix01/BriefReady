"""V3 Semantic Decision-State & Exclusion Tracker.

Replaces brittle V2 substring checks (`if pat.lower() in combined_lower`) with semantic +
linguistic + neural NLI state classification across 7 explicit decision states:
  - confirmed: explicitly decided in the original request or a prior clarification answer
  - unclear: mentioned vaguely or explicitly marked undecided ("I haven't decided who provides photos")
  - missing: relevant project gap not yet addressed
  - deferred: explicitly postponed ("decide later", "Phase 2")
  - not_applicable: explicitly excluded ("no online payments", "users pay at the gym") or N/A
  - contradicted: conflicts with another statement or earlier decision
  - awaiting_approval: AI-suggested or pending human sign-off

Also provides stable semantic `decision_id` generation so answered questions are never repeated.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any, Literal, Optional

from app.ai.models.neural_models import embedding_engine, nli_engine
from app.ai.retrieval.rag_engine import cosine_sim
from app.schemas.contracts import ClarificationItemInput, RequirementOut

DecisionState = Literal[
    "confirmed",
    "unclear",
    "missing",
    "deferred",
    "not_applicable",
    "contradicted",
    "awaiting_approval",
]

# Phrases showing a topic is explicitly UNDECIDED (must NEVER mark a decision confirmed!)
UNDECIDED_PATTERNS = re.compile(
    r"\b(?:haven't\s+decided|have\s+not\s+decided|not\s+decided|not\s+sure|unsure|"
    r"don't\s+know|do\s+not\s+know|haven't\s+finalized|not\s+finalized|tbd|to\s+be\s+decided|"
    r"still\s+figuring\s+out|need\s+to\s+decide|undecided|unclear\s+about|open\s+to\s+suggestions|"
    r"we'll\s+see|will\s+decide\s+later|abhi\s+decide\s+nahi|pata\s+nahi)\b",
    re.IGNORECASE,
)

# Phrases showing an explicit EXCLUSION (making related feature questions not_applicable!)
EXCLUSION_PATTERNS = re.compile(
    r"\b(?:do\s+not\s+need|don't\s+need|dont\s+need|no\s+need\s+for|not\s+required|"
    r"no\s+online|without|exclude|excluding|out\s+of\s+scope|skip|won't\s+need|"
    r"no\s+payment|pay\s+in\s+person|pay\s+at\s+the\s+(?:gym|desk|reception|counter|clinic|office|venue)|"
    r"cash\s+only|offline\s+only|nahi\s+chahiye|mat\s+dalna)\b",
    re.IGNORECASE,
)

# Domain-agnostic concept groups linking exclusions to follow-up questions that must be suppressed
EXCLUSION_CONCEPT_MAP: list[tuple[set[str], set[str]]] = [
    (
        {"payment", "payments", "checkout", "stripe", "razorpay", "paypal", "billing", "card", "upi", "pay at the", "pay in person", "cash only", "online payment"},
        {"payment", "payments", "gateway", "stripe", "razorpay", "paypal", "checkout", "billing", "refund", "invoice", "card", "upi", "subscription billing"},
    ),
    (
        {"user accounts", "login", "authentication", "sign up", "signup", "registration", "member login", "patient portal"},
        {"login", "authentication", "oauth", "password", "sso", "signup", "user account", "account role"},
    ),
    (
        {"mobile app", "ios app", "android app", "native app"},
        {"app store", "play store", "ios", "android", "push notification", "mobile app"},
    ),
    (
        {"cms", "blog", "admin panel", "admin dashboard"},
        {"cms", "admin panel", "blog", "content management"},
    ),
    (
        {"cloud", "internet", "online sync"},
        {"cloud hosting", "aws", "azure", "cloud sync", "saas hosting"},
    ),
    (
        {"delivery", "food ordering", "online ordering", "ecommerce", "cart"},
        {"shipping", "delivery zone", "shopping cart", "order tracking", "fulfillment"},
    ),
]

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "what", "which", "who", "when", "where",
    "how", "will", "should", "would", "could", "your", "our", "you", "are", "from", "into",
    "have", "need", "want", "please", "about", "there", "their", "they", "been", "being",
    "project", "system", "feature", "requirements", "requirement", "confirmed", "clarify",
    "question", "answer", "provide", "include", "included", "does", "do", "can", "any",
}


def make_decision_id(dimension: str, topic_key: str) -> str:
    """Create a deterministic, persistent semantic decision ID (never positional Q-001)."""
    clean_dim = re.sub(r"[^a-z0-9]+", "_", dimension.lower()).strip("_")[:24] or "general"
    toks = sorted({t for t in re.findall(r"[a-z0-9]+", topic_key.lower()) if len(t) >= 3 and t not in STOPWORDS})
    slug_core = "_".join(toks[:4]) or "scope"
    digest = hashlib.sha256(f"{clean_dim}::{slug_core}".encode("utf-8")).hexdigest()[:8]
    return f"dec_{clean_dim}_{slug_core[:24]}_{digest}"


def _content_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) >= 3 and t not in STOPWORDS}


@dataclass
class DecisionEvaluation:
    decision_id: str
    topic: str
    state: DecisionState
    evidence: Optional[str] = None
    reason: str = ""


class DecisionStateTracker:
    """Tracks resolved, undecided, deferred, and excluded decisions for a project analysis run."""

    def __init__(
        self,
        original_text: str,
        sentences: list[dict[str, Any]],
        requirements: list[RequirementOut],
        clarifications: list[ClarificationItemInput],
    ) -> None:
        self.original_text = original_text
        self.sentences = sentences
        self.requirements = requirements
        self.clarifications = clarifications

        # Separate sentences into affirmative facts vs explicitly undecided vs explicitly excluded
        self.undecided_sentences: list[str] = []
        self.exclusion_clauses: list[str] = []
        self.decided_fact_sentences: list[str] = []

        for s in sentences:
            raw_st = s["text"].strip()
            if not raw_st:
                continue
            # Split mixed clauses (e.g. "Build catalog site, without online payments") so an exclusion tail never hides affirmative requirements
            sub_clauses = [
                c.strip(" ,;")
                for c in re.split(
                    r"(?:\s*;\s*|\s*,\s*(?=(?:but|however|except|excluding|without)\b)|\s+(?=(?:without|excluding|except\s+for)\b))",
                    raw_st,
                    flags=re.IGNORECASE,
                )
                if c and c.strip(" ,;")
            ]
            for st in sub_clauses:
                if UNDECIDED_PATTERNS.search(st):
                    self.undecided_sentences.append(st)
                elif EXCLUSION_PATTERNS.search(st):
                    self.exclusion_clauses.append(st)
                else:
                    self.decided_fact_sentences.append(st)

        # Also harvest confirmed negative constraints and clarification answers
        for r in requirements:
            if r.requirement_type == "negative_constraint":
                self.exclusion_clauses.append(f"{r.title}. {r.source_quote or ''}")

        self.answered_records: list[dict[str, Any]] = []
        self.deferred_records: list[dict[str, Any]] = []
        self.na_records: list[dict[str, Any]] = []

        for c in clarifications:
            ans_clean = (c.answer or "").strip()
            rec = {
                "question_id": c.question_id,
                "question": c.question,
                "answer": ans_clean,
                "answer_type": c.answer_type,
                "combined": f"{c.question} -> {ans_clean}",
            }
            if c.answer_type == "not_applicable":
                self.na_records.append(rec)
                self.exclusion_clauses.append(f"{c.question} {ans_clean}")
            elif c.answer_type in {"decide_later", "skipped"}:
                self.deferred_records.append(rec)
            elif c.answer_type == "not_sure" or UNDECIDED_PATTERNS.search(ans_clean):
                self.undecided_sentences.append(rec["combined"])
            elif ans_clean:
                self.answered_records.append(rec)
                # If the customer's answer explicitly excludes a feature (e.g., "No, users pay at the gym")
                if c.answer_type == "no" or EXCLUSION_PATTERNS.search(ans_clean):
                    self.exclusion_clauses.append(f"{c.question} {ans_clean}")
                self.decided_fact_sentences.append(rec["combined"])

        # Precompute neural embeddings for fast semantic matching across checks
        self._fact_texts = self.decided_fact_sentences[:40]
        self._fact_embs = embedding_engine.embed_batch(self._fact_texts) if self._fact_texts else []

        self._ans_texts = [r["combined"] for r in self.answered_records]
        self._ans_q_texts = [r["question"] for r in self.answered_records]
        self._ans_q_embs = embedding_engine.embed_batch(self._ans_q_texts) if self._ans_q_texts else []

        self._def_q_texts = [r["question"] for r in self.deferred_records]
        self._def_q_embs = embedding_engine.embed_batch(self._def_q_texts) if self._def_q_texts else []

        self._na_q_texts = [r["question"] for r in self.na_records]
        self._na_q_embs = embedding_engine.embed_batch(self._na_q_texts) if self._na_q_texts else []

        self._excl_embs = embedding_engine.embed_batch(self.exclusion_clauses[:30]) if self.exclusion_clauses else []

    def is_topic_excluded(self, question_or_topic: str) -> tuple[bool, Optional[str]]:
        """Check whether a question asks about an explicitly excluded capability."""
        q_low = question_or_topic.lower()
        q_toks = _content_tokens(question_or_topic)

        # 1. Concept-group check against exclusion clauses
        for excl_clause in self.exclusion_clauses:
            e_low = excl_clause.lower()
            e_toks = _content_tokens(excl_clause)
            for excl_triggers, suppress_terms in EXCLUSION_CONCEPT_MAP:
                excl_hit = any(t in e_low for t in excl_triggers)
                q_hit = any(t in q_low for t in suppress_terms)
                if excl_hit and q_hit:
                    # Make sure the question isn't explicitly asking to confirm a contradiction
                    if "conflict" not in q_low and "contradict" not in q_low:
                        return True, excl_clause[:160]

            # Direct content overlap with an explicit negative constraint
            overlap = q_toks & e_toks
            if len(overlap) >= 2 and "conflict" not in q_low and "contradict" not in q_low:
                return True, excl_clause[:160]

        # 2. Semantic embedding similarity to exclusion clauses (for unfamiliar domains!)
        if self._excl_embs:
            q_emb = embedding_engine.embed_one(question_or_topic)
            best_sim = 0.0
            best_clause = ""
            for clause, c_emb in zip(self.exclusion_clauses[:30], self._excl_embs):
                sim = cosine_sim(q_emb, c_emb)
                if sim > best_sim:
                    best_sim = sim
                    best_clause = clause
            if best_sim >= 0.78 and "conflict" not in q_low and "contradict" not in q_low:
                return True, best_clause[:160]

        return False, None

    def is_explicitly_undecided(self, topic_or_question: str) -> tuple[bool, Optional[str]]:
        """Return True if the user explicitly stated they have NOT decided this topic yet."""
        if not self.undecided_sentences:
            return False, None
        q_toks = _content_tokens(topic_or_question)
        q_emb = embedding_engine.embed_one(topic_or_question)
        u_embs = embedding_engine.embed_batch(self.undecided_sentences[:20])
        for sent, u_emb in zip(self.undecided_sentences[:20], u_embs):
            overlap = q_toks & _content_tokens(sent)
            sim = cosine_sim(q_emb, u_emb)
            if len(overlap) >= 1 and sim >= 0.45:
                return True, sent
            if sim >= 0.68:
                return True, sent
        return False, None

    def evaluate_question_state(
        self,
        question_text: str,
        dimension: str,
        topic_title: str = "",
        is_conflict: bool = False,
    ) -> DecisionEvaluation:
        """Determine the semantic state of a candidate clarification question before displaying it."""
        dec_id = make_decision_id(dimension, topic_title or question_text)

        if is_conflict:
            return DecisionEvaluation(
                decision_id=dec_id,
                topic=topic_title or question_text[:80],
                state="contradicted",
                reason="Direct contradiction detected; must be resolved explicitly.",
            )

        q_emb = embedding_engine.embed_one(question_text)
        q_toks = _content_tokens(f"{topic_title} {question_text}")

        # 1. Check if explicitly marked N/A in prior clarification answers
        for rec, emb in zip(self.na_records, self._na_q_embs):
            if cosine_sim(q_emb, emb) >= 0.68:
                return DecisionEvaluation(
                    decision_id=dec_id,
                    topic=topic_title or question_text[:80],
                    state="not_applicable",
                    evidence=rec["combined"],
                    reason="Marked not applicable in prior clarification.",
                )

        # 2. Check if explicitly excluded in original text or prior answers
        excl, excl_ev = self.is_topic_excluded(f"{topic_title} {question_text}")
        if excl:
            return DecisionEvaluation(
                decision_id=dec_id,
                topic=topic_title or question_text[:80],
                state="not_applicable",
                evidence=excl_ev,
                reason="Topic was explicitly excluded from scope.",
            )

        # 3. Check if already answered in prior clarification Q&A (semantic similarity + token check)
        for rec, emb in zip(self.answered_records, self._ans_q_embs):
            sim = cosine_sim(q_emb, emb)
            tok_overlap = len(q_toks & _content_tokens(rec["question"])) / max(len(q_toks), 1)
            if sim >= 0.66 or tok_overlap >= 0.55:
                return DecisionEvaluation(
                    decision_id=dec_id,
                    topic=topic_title or question_text[:80],
                    state="confirmed",
                    evidence=rec["combined"],
                    reason="Already answered by stakeholder in a prior clarification turn.",
                )

        # 4. Check if explicitly deferred
        for rec, emb in zip(self.deferred_records, self._def_q_embs):
            if cosine_sim(q_emb, emb) >= 0.68:
                return DecisionEvaluation(
                    decision_id=dec_id,
                    topic=topic_title or question_text[:80],
                    state="deferred",
                    evidence=rec["combined"],
                    reason="Stakeholder deferred this decision to later.",
                )

        # 5. Check if explicitly marked UNDECIDED in source ("haven't decided who provides photos")
        undec, undec_ev = self.is_explicitly_undecided(f"{topic_title} {question_text}")
        if undec:
            return DecisionEvaluation(
                decision_id=dec_id,
                topic=topic_title or question_text[:80],
                state="unclear",
                evidence=undec_ev,
                reason="Explicitly marked undecided in customer statement — must remain open for clarification.",
            )

        # 6. Check if already explicitly answered in the original request text itself (semantic + NLI guard)
        # Dimension-specific structural checks first
        dim_low = dimension.lower()
        q_low = f"{topic_title} {question_text}".lower()
        if dim_low == "timeline" and any(r.category == "timeline" and r.status == "confirmed" for r in self.requirements):
            if not re.search(r"\b(?:milestone|phase|handoff|content\s+ready)\b", q_low):
                ev_req = next(r for r in self.requirements if r.category == "timeline" and r.status == "confirmed")
                return DecisionEvaluation(
                    decision_id=dec_id,
                    topic=topic_title or question_text[:80],
                    state="confirmed",
                    evidence=ev_req.source_quote,
                    reason="Exact timeline/deadline is already explicitly stated in the request.",
                )
        if dim_low == "budget" and any(r.category == "budget" and r.status == "confirmed" for r in self.requirements):
            ev_req = next(r for r in self.requirements if r.category == "budget" and r.status == "confirmed")
            return DecisionEvaluation(
                decision_id=dec_id,
                topic=topic_title or question_text[:80],
                state="confirmed",
                evidence=ev_req.source_quote,
                reason="Budget range/cap is already explicitly stated in the request.",
            )

        # Explicit revision round count already confirmed in original text or answers
        if re.search(r"\b(?:revision|revisions|edit\s+rounds?)\b", q_low) and re.search(r"\b(?:how\s+many|number\s+of|rounds?\s+(?:are|should\s+be)\s+included|included\s+revisions?)\b", q_low):
            rev_m = re.search(
                r"\b(?:\d+|one|two|three|four|five|unlimited)\s+(?:rounds?\s+of\s+)?(?:free\s+)?(?:revisions?|revision\s+rounds?|edit\s+rounds?)\b",
                self.original_text,
                re.IGNORECASE,
            )
            if rev_m:
                return DecisionEvaluation(
                    decision_id=dec_id,
                    topic=topic_title or question_text[:80],
                    state="confirmed",
                    evidence=rev_m.group(0),
                    reason="Revision round count is already explicitly confirmed in the customer request.",
                )

        # Explicit video resolution / duration / quantity already stated
        if re.search(r"\b(?:resolution|4k|1080p|export\s+quality)\b", q_low) and re.search(r"\b(?:4k|2160p|1080p|full\s+hd|720p)\b", self.original_text, re.I):
            if not re.search(r"\b(?:aspect\s+ratio|vertical|9:16|16:9|codec|frame\s+rate)\b", q_low):
                res_m = re.search(r"\b(?:4k|2160p|1080p|full\s+hd|720p)\b", self.original_text, re.I)
                return DecisionEvaluation(
                    decision_id=dec_id,
                    topic=topic_title or question_text[:80],
                    state="confirmed",
                    evidence=res_m.group(0) if res_m else None,
                    reason="Export resolution is already explicitly stated in the request.",
                )

        # Reject questions asking whether an ALREADY-CONFIRMED mandatory deliverable/feature is optional/Phase 2
        if re.search(r"\b(?:optional|nice\s+to\s+have|saved\s+for\s+later|phase\s*2|later\s+phase|should\s+.{2,45}\s+be\s+(?:included|optional))\b", q_low):
            for r in self.requirements:
                if r.status != "confirmed" or r.requirement_type == "negative_constraint":
                    continue
                r_toks = _content_tokens(f"{r.title} {r.source_quote or ''}")
                if len(r_toks) >= 1 and len(q_toks & r_toks) >= min(2, len(r_toks)):
                    return DecisionEvaluation(
                        decision_id=dec_id,
                        topic=topic_title or question_text[:80],
                        state="confirmed",
                        evidence=r.source_quote or r.title,
                        reason=f"'{r.title}' is already explicitly requested and confirmed — do not treat it as optional.",
                    )

        # Semantic check against decided fact sentences in original text + answers
        if self._fact_embs:
            best_sim = 0.0
            best_fact = ""
            for fact, f_emb in zip(self._fact_texts, self._fact_embs):
                sim = cosine_sim(q_emb, f_emb)
                if sim > best_sim:
                    best_sim = sim
                    best_fact = fact
            # Require high semantic match AND NLI confirmation that the fact answers the decision (not just mentions the topic!)
            if best_sim >= 0.72 and best_fact:
                hyp = f"The decision about {topic_title or question_text[:70]} is already specified."
                nli_res = nli_engine.predict(best_fact, hyp)
                if nli_res is None:
                    # Conservative check: require concrete commitment verb in fact sentence
                    if re.search(r"\b(?:will\s+provide|already\s+have|confirmed|exact|specifically|approved|using|on\s+aws|on\s+vercel|by\s+\d|manual\s+approval|instant\s+confirmation)\b", best_fact, re.I):
                        return DecisionEvaluation(
                            decision_id=dec_id,
                            topic=topic_title or question_text[:80],
                            state="confirmed",
                            evidence=best_fact[:180],
                            reason="Decision appears explicitly addressed in source statement.",
                        )
                else:
                    p_entail = nli_res.scores.get("entailment", 0.0)
                    p_contra = nli_res.scores.get("contradiction", 0.0)
                    if p_entail >= 0.55 and p_contra < 0.25:
                        return DecisionEvaluation(
                            decision_id=dec_id,
                            topic=topic_title or question_text[:80],
                            state="confirmed",
                            evidence=best_fact[:180],
                            reason=f"Neural NLI verified decision already specified in source (p_entail={p_entail:.2f}).",
                        )

        return DecisionEvaluation(
            decision_id=dec_id,
            topic=topic_title or question_text[:80],
            state="missing",
            reason="Genuine unresolved decision relevant to this request.",
        )

    def summarize_states(self) -> list[dict[str, Any]]:
        """Return a transparent audit list of already-tracked exclusions, answers, deferred & undecided items."""
        out: list[dict[str, Any]] = []
        for rec in self.answered_records:
            out.append({
                "decision_id": make_decision_id("clarification", rec["question"]),
                "topic": rec["question"][:120],
                "state": "confirmed",
                "evidence": rec["answer"][:180],
            })
        for rec in self.deferred_records:
            out.append({
                "decision_id": make_decision_id("clarification", rec["question"]),
                "topic": rec["question"][:120],
                "state": "deferred",
                "evidence": rec["answer"][:180],
            })
        for rec in self.na_records:
            out.append({
                "decision_id": make_decision_id("clarification", rec["question"]),
                "topic": rec["question"][:120],
                "state": "not_applicable",
                "evidence": rec["answer"][:180],
            })
        for ex in self.exclusion_clauses[:10]:
            out.append({
                "decision_id": make_decision_id("exclusion", ex),
                "topic": ex[:120],
                "state": "not_applicable",
                "evidence": ex[:180],
            })
        for ud in self.undecided_sentences[:10]:
            out.append({
                "decision_id": make_decision_id("undecided", ud),
                "topic": ud[:120],
                "state": "unclear",
                "evidence": ud[:180],
            })
        return out
