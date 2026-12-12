"""Strict Pydantic v2 schemas for API requests, responses, and AI output contracts."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, EmailStr, Field

PROJECT_CATEGORIES = [
    "website_development",
    "mobile_app_development",
    "ui_ux_design",
    "graphic_design",
    "logo_design",
    "video_editing",
    "content_creation",
    "digital_marketing",
    "software_development",
    "ai_ml_projects",
    "custom_projects",
]


# ---------------------------------------------------------------------------
# Auth Schemas
# ---------------------------------------------------------------------------
class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=180)
    password: str = Field(min_length=8, max_length=128)
    role: Literal["freelancer", "customer"] = "freelancer"
    organization: Optional[str] = Field(default=None, max_length=180)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=180)
    organization: Optional[str] = Field(default=None, max_length=180)


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    organization: Optional[str] = None
    is_demo: bool = False
    created_at: datetime


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: UserOut


# ---------------------------------------------------------------------------
# AI Structured Output Contract (Section 11)
# ---------------------------------------------------------------------------
class EvidenceItem(BaseModel):
    source_id: str = "SRC-001"
    source_quote: str
    source_start: int = -1
    source_end: int = -1
    page_number: int = 1
    exact_match_verified: bool = False
    nli_label: Literal["entailment", "neutral", "contradiction"] = "entailment"
    nli_confidence: float = 0.0


class RequirementOut(BaseModel):
    id: str
    req_code: str = ""
    title: str
    description: str
    category: str = "functional"
    requirement_type: str = "functional"
    status: Literal["confirmed", "unclear", "missing", "rejected", "not_applicable"]
    priority: Literal["high", "medium", "low"] = "medium"
    priority_source: Literal["customer_confirmed", "ai_suggested", "pending"] = "ai_suggested"
    priority_score: float = 0.5
    priority_justification: Optional[str] = None
    verification_label: str = "Needs review"
    source_id: Optional[str] = "SRC-001"
    source_quote: Optional[str] = None
    source_start: int = -1
    source_end: int = -1
    page_number: int = 1
    exact_match_verified: bool = False
    semantic_support: Literal["supported", "partial", "contradicted", "unsupported", "unverified"] = "unverified"
    uncertainty_reason: Optional[str] = None
    related_question_id: Optional[str] = None
    requires_human_review: bool = False
    human_corrected: bool = False
    provenance: str = "customer_stated"


class MissingDecisionOut(BaseModel):
    id: str
    decision_id: str = ""
    title: str
    description: str
    dimension: str
    status: Literal["missing"] = "missing"
    decision_state: Literal[
        "confirmed", "unclear", "missing", "deferred", "not_applicable", "contradicted", "awaiting_approval"
    ] = "missing"
    priority: Literal["high", "medium", "low"] = "high"
    priority_justification: Optional[str] = None
    affected_deliverables: list[str] = Field(default_factory=list)
    source_quote: Optional[str] = None
    is_critical: bool = True


class ClarificationQuestionOut(BaseModel):
    id: str
    decision_id: str = ""
    question_code: str = "Q-001"
    question: str
    simple_question: str
    priority: Literal["high", "medium", "low"] = "high"
    priority_score: float = 0.5
    priority_justification: Optional[str] = None
    reason: str
    dimension: str = "functional"
    status: str = "open"
    resolution_status: Literal[
        "confirmed", "unclear", "missing", "deferred", "not_applicable", "contradicted", "awaiting_approval"
    ] = "missing"
    related_requirement_ids: list[str] = Field(default_factory=list)
    source_evidence: Optional[str] = None
    affected_deliverables: list[str] = Field(default_factory=list)
    allows_open_answer: bool = True
    generation_mode: str = "deterministic_fallback"
    suggested_options: list[str] = Field(default_factory=list)
    answers: list[dict[str, Any]] = Field(default_factory=list)


class ConflictOut(BaseModel):
    id: str
    title: str
    description: str
    severity: Literal["high", "medium", "low"] = "high"
    quotes: list[str] = Field(default_factory=list)
    resolution_question: str


class ReadinessCategoryScore(BaseModel):
    category: str
    label: str
    weight: float
    effective_weight: float
    resolved: int
    total: int
    score: float
    applicable: bool = True


class ReadinessOut(BaseModel):
    score: float
    label: str
    formula: str
    categories: list[ReadinessCategoryScore] = Field(default_factory=list)
    critical_unresolved: list[str] = Field(default_factory=list)
    score_reasons: list[str] = Field(default_factory=list)
    improvement_actions: list[str] = Field(default_factory=list)
    previous_score: Optional[float] = None
    score_delta: Optional[float] = None
    change_summary: list[str] = Field(default_factory=list)


class BriefSectionItem(BaseModel):
    text: str
    provenance: Literal["customer_stated", "ai_suggestion", "freelancer_decision", "pending_approval", "to_be_confirmed"] = "customer_stated"
    source_quote: Optional[str] = None


class GeneratedBriefOut(BaseModel):
    project_title: str
    project_objective: str
    confirmed_scope: list[BriefSectionItem] = Field(default_factory=list)
    confirmed_functional_requirements: list[BriefSectionItem] = Field(default_factory=list)
    confirmed_non_functional_requirements: list[BriefSectionItem] = Field(default_factory=list)
    deliverables_checklist: list[BriefSectionItem] = Field(default_factory=list)
    design_preferences: str = "To be confirmed"
    constraints: list[BriefSectionItem] = Field(default_factory=list)
    responsibilities: str = "To be confirmed"
    deadline: str = "To be confirmed"
    budget: str = "To be confirmed"
    acceptance_criteria: str = "To be confirmed"
    dependencies: list[str] = Field(default_factory=list)
    open_decisions: list[str] = Field(default_factory=list)
    clarification_questions: list[str] = Field(default_factory=list)
    markdown: str = ""


class StageLogOut(BaseModel):
    stage: str
    status: str
    duration_ms: int
    detail: str


class AnalysisMetadataOut(BaseModel):
    correlation_id: str
    provider_used: str
    model_used: str
    processing_mode: Literal["llm_enhanced", "local_model", "deterministic_fallback"] = "deterministic_fallback"
    stage_modes: dict[str, str] = Field(default_factory=dict)
    embedding_model: str = "BAAI/bge-small-en-v1.5 (ONNX)"
    embedding_is_neural: bool = False
    nli_model: str = "cross-encoder/nli-deberta-v3-xsmall (ONNX)"
    nli_is_neural: bool = False
    project_memory_hits: int = 0
    used_fallback: bool
    fallback_notice: Optional[str] = None
    latency_ms: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    prompt_injection_warnings: list[str] = Field(default_factory=list)
    critic_summary: dict[str, Any] = Field(default_factory=dict)
    domain_profile: dict[str, Any] = Field(default_factory=dict)
    what_changed: list[str] = Field(default_factory=list)
    external_processing_notice: str = (
        "Guest requests are processed transiently and are not permanently stored unless saved to an account."
    )
    stage_logs: list[StageLogOut] = Field(default_factory=list)


class AnalyseRequest(BaseModel):
    request_text: str = Field(min_length=1, max_length=25000)
    project_category: Optional[str] = None
    project_title: Optional[str] = None


class ClarificationItemInput(BaseModel):
    question_id: str
    question: str
    answer: str
    answer_type: Literal["yes", "no", "not_sure", "custom", "decide_later", "not_applicable", "skipped"] = "custom"


class AnalyseClarifyRequest(BaseModel):
    original_request: str = Field(min_length=1, max_length=25000)
    project_category: Optional[str] = None
    project_title: Optional[str] = None
    clarifications: list[ClarificationItemInput] = Field(default_factory=list)


class AnalysisResultOut(BaseModel):
    original_request: str
    project_category: str
    detected_category_confidence: float = 0.0
    category_overridden: bool = False
    requirements: list[RequirementOut] = Field(default_factory=list)
    confirmed_requirements: list[RequirementOut] = Field(default_factory=list)
    unclear_requirements: list[RequirementOut] = Field(default_factory=list)
    missing_decisions: list[MissingDecisionOut] = Field(default_factory=list)
    clarification_questions: list[ClarificationQuestionOut] = Field(default_factory=list)
    conflicts: list[ConflictOut] = Field(default_factory=list)
    decision_states: list[dict[str, Any]] = Field(default_factory=list)
    readiness: ReadinessOut
    brief: GeneratedBriefOut
    rag_context_used: list[dict[str, Any]] = Field(default_factory=list)
    metadata: AnalysisMetadataOut


# ---------------------------------------------------------------------------
# Project, Collaboration, Brief, Task, Comment, Change Schemas
# ---------------------------------------------------------------------------
class ProjectCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    customer_name: str = Field(default="", max_length=180)
    customer_email: Optional[EmailStr] = None
    category: str = "auto"
    initial_request: str = Field(min_length=1, max_length=25000)
    analyse_immediately: bool = True
    expected_delivery: Optional[str] = None


class ProjectUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    customer_name: Optional[str] = Field(default=None, max_length=180)
    customer_email: Optional[EmailStr] = None
    category: Optional[str] = None
    status: Optional[Literal["awaiting_clarification", "under_review", "approved", "active", "completed", "archived"]] = None
    expected_delivery: Optional[str] = None


class RequirementUpdateRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[Literal["confirmed", "unclear", "missing", "rejected", "not_applicable"]] = None
    priority: Optional[Literal["high", "medium", "low"]] = None
    uncertainty_reason: Optional[str] = None
    provenance: Optional[str] = None
    requires_human_review: Optional[bool] = None


class QuestionAnswerRequest(BaseModel):
    answer_type: Literal["yes", "no", "not_sure", "custom", "decide_later", "not_applicable", "skipped"] = "custom"
    answer_text: str = Field(default="", max_length=5000)
    rerun_analysis: bool = True
    idempotency_key: Optional[str] = Field(default=None, max_length=120)


class InvitationCreateRequest(BaseModel):
    recipient_email: Optional[EmailStr] = None
    recipient_name: Optional[str] = Field(default=None, max_length=180)
    expiry_hours: Optional[int] = Field(default=None, ge=1, le=720)
    passcode: Optional[str] = Field(default=None, min_length=4, max_length=64)


class InvitationAcceptRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=180)
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    otp_code: Optional[str] = Field(default=None, min_length=6, max_length=8)
    passcode: Optional[str] = Field(default=None, min_length=4, max_length=64)


class InvitationOTPRequest(BaseModel):
    email: EmailStr


class BriefCreateRequest(BaseModel):
    label: Optional[str] = None
    content_json: dict[str, Any]
    markdown_text: str


class BriefUpdateRequest(BaseModel):
    label: Optional[str] = None
    content_json: Optional[dict[str, Any]] = None
    markdown_text: Optional[str] = None
    status: Optional[Literal["draft", "under_review"]] = None


class BriefApproveRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=1000)
    expected_content_hash: Optional[str] = Field(default=None, max_length=128)


class MilestoneCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    description: str = ""
    sequence_order: int = 1
    target_date: Optional[str] = None


class MilestoneUpdateRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    sequence_order: Optional[int] = None
    status: Optional[Literal["not_started", "in_progress", "completed"]] = None
    target_date: Optional[str] = None


class TaskCreateRequest(BaseModel):
    title: str = Field(min_length=2, max_length=220)
    description: str = ""
    milestone_id: Optional[str] = None
    requirement_id: Optional[str] = None
    status: Literal["not_started", "in_progress", "blocked", "under_review", "completed"] = "not_started"
    priority: Literal["high", "medium", "low"] = "medium"
    weight: float = Field(default=1.0, gt=0)
    customer_visible: bool = True
    required_customer_input: Optional[str] = None
    acceptance_check: Optional[str] = None
    estimated_effort: Optional[str] = Field(default=None, max_length=64)
    planned_date: Optional[str] = None
    progress_note: Optional[str] = Field(default=None, max_length=2000)
    depends_on: list[str] = Field(default_factory=list)


class TaskUpdateRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    milestone_id: Optional[str] = None
    status: Optional[Literal["not_started", "in_progress", "blocked", "under_review", "completed"]] = None
    priority: Optional[Literal["high", "medium", "low"]] = None
    weight: Optional[float] = Field(default=None, gt=0)
    is_applicable: Optional[bool] = None
    customer_visible: Optional[bool] = None
    required_customer_input: Optional[str] = None
    acceptance_check: Optional[str] = None
    estimated_effort: Optional[str] = Field(default=None, max_length=64)
    planned_date: Optional[str] = None
    progress_note: Optional[str] = Field(default=None, max_length=2000)


class CommentCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=5000)
    comment_type: Literal["comment", "feedback", "private_note"] = "comment"
    visibility: Literal["shared", "freelancer_only"] = "shared"
    parent_id: Optional[str] = None


class ChangeRequestCreate(BaseModel):
    request_text: str = Field(min_length=3, max_length=5000)


class ChangeRequestReview(BaseModel):
    decision: Literal["accepted", "rejected", "clarification_requested"]
    reviewer_note: Optional[str] = Field(default=None, max_length=2000)
    create_revised_brief: bool = True


class AssistantQueryRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
