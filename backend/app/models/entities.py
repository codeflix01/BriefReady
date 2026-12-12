"""Normalized SQLAlchemy 2.0 data model for BriefReady (22 core tables)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(180), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="freelancer")  # freelancer | customer | admin
    organization: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    sessions: Mapped[list["UserSession"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class UserSession(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    user: Mapped["User"] = relationship(back_populates="sessions")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="website_development")
    customer_name: Mapped[str] = mapped_column(String(180), nullable=False, default="")
    customer_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="awaiting_clarification",
    )  # awaiting_clarification | under_review | approved | active | completed | archived
    readiness_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    readiness_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    expected_delivery: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    members: Mapped[list["ProjectMember"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    sources: Mapped[list["SourceDocument"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    requirements: Mapped[list["Requirement"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    questions: Mapped[list["ClarificationQuestion"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    brief_versions: Mapped[list["BriefVersion"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    tasks: Mapped[list["Task"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    milestones: Mapped[list["Milestone"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    comments: Mapped[list["ProjectComment"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    change_requests: Mapped[list["ChangeRequest"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # freelancer | customer
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="members")
    user: Mapped["User"] = relationship()


class Invitation(Base):
    __tablename__ = "invitations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    recipient_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    recipient_name: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    otp_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    otp_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    passcode_hash: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    passcode_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class SourceDocument(Base):
    __tablename__ = "source_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_code: Mapped[str] = mapped_column(String(24), nullable=False, default="SRC-001")
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="pasted_text")  # pasted_text | pdf | docx | txt | image | clarification_answer
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="Initial Project Request")
    filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    extraction_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")  # ok | partial_ocr | warning | error
    extraction_warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="shared")  # shared | freelancer_only
    uploaded_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="sources")
    chunks: Mapped[list["SourceChunk"]] = relationship(back_populates="source", cascade="all, delete-orphan")


class SourceChunk(Base):
    __tablename__ = "source_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id: Mapped[str] = mapped_column(String(36), ForeignKey("source_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="shared")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    source: Mapped["SourceDocument"] = relationship(back_populates="chunks")


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider_used: Mapped[str] = mapped_column(String(64), nullable=False)
    model_used: Mapped[str] = mapped_column(String(128), nullable=False)
    processing_mode: Mapped[str] = mapped_column(String(48), nullable=False, default="deterministic_fallback")
    stage_modes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    critic_summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    domain_profile: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False, default="BAAI/bge-small-en-v1.5 (ONNX)")
    nli_model: Mapped[str] = mapped_column(String(128), nullable=False, default="cross-encoder/nli-deberta-v3-xsmall (ONNX)")
    used_fallback: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stage_logs: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    conflicts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    warnings: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Requirement(Base):
    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    req_code: Mapped[str] = mapped_column(String(24), nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="functional")
    requirement_type: Mapped[str] = mapped_column(String(48), nullable=False, default="functional")  # functional | non_functional | constraint | deliverable | timeline | budget | responsibility | design | negative_constraint
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="unclear")  # confirmed | unclear | missing | rejected | not_applicable
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")  # high | medium | low
    priority_source: Mapped[str] = mapped_column(String(32), nullable=False, default="ai_suggested")
    priority_justification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    verification_label: Mapped[str] = mapped_column(String(48), nullable=False, default="Needs review")
    uncertainty_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    semantic_support: Mapped[str] = mapped_column(String(32), nullable=False, default="unverified")  # supported | partial | contradicted | unsupported | unverified
    requires_human_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    human_corrected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    provenance: Mapped[str] = mapped_column(String(32), nullable=False, default="customer_stated")  # customer_stated | ai_suggestion | freelancer_decision | pending_approval
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="requirements")
    evidences: Mapped[list["RequirementEvidence"]] = relationship(back_populates="requirement", cascade="all, delete-orphan")


class RequirementEvidence(Base):
    __tablename__ = "requirement_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    requirement_id: Mapped[str] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("source_documents.id", ondelete="SET NULL"), nullable=True)
    source_code: Mapped[str] = mapped_column(String(24), nullable=False, default="SRC-001")
    source_quote: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False, default=-1)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False, default=-1)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    exact_match_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    nli_label: Mapped[str] = mapped_column(String(32), nullable=False, default="entailment")  # entailment | neutral | contradiction
    nli_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    requirement: Mapped["Requirement"] = relationship(back_populates="evidences")


class ClarificationQuestion(Base):
    __tablename__ = "clarification_questions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    question_code: Mapped[str] = mapped_column(String(24), nullable=False, default="Q-001")
    decision_id: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    simple_question_text: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    dimension: Mapped[str] = mapped_column(String(48), nullable=False, default="functional")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="high")  # high | medium | low
    priority_justification: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    affected_deliverables: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    related_requirement_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    generation_mode: Mapped[str] = mapped_column(String(48), nullable=False, default="deterministic_fallback")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open")  # open | answered | skipped | not_applicable | pending
    suggested_options: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="questions")
    answers: Mapped[list["ClarificationAnswer"]] = relationship(back_populates="question", cascade="all, delete-orphan")


class ClarificationAnswer(Base):
    __tablename__ = "clarification_answers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    question_id: Mapped[str] = mapped_column(String(36), ForeignKey("clarification_questions.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    answered_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    answered_by_role: Mapped[str] = mapped_column(String(32), nullable=False, default="customer")
    answer_type: Mapped[str] = mapped_column(String(24), nullable=False, default="custom")  # yes | no | not_sure | custom | decide_later | not_applicable
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_document_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("source_documents.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    question: Mapped["ClarificationQuestion"] = relationship(back_populates="answers")


class BriefVersion(Base):
    __tablename__ = "brief_versions"
    __table_args__ = (UniqueConstraint("project_id", "version_number", name="uq_brief_version"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    label: Mapped[str] = mapped_column(String(80), nullable=False, default="Draft v1")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="draft")  # draft | under_review | approved | superseded
    content_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    markdown_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    source_references: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by_label: Mapped[str] = mapped_column(String(120), nullable=False, default="AI Engine")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="brief_versions")
    approvals: Mapped[list["BriefApproval"]] = relationship(back_populates="brief_version", cascade="all, delete-orphan")


class BriefApproval(Base):
    __tablename__ = "brief_approvals"
    __table_args__ = (UniqueConstraint("brief_version_id", "user_id", name="uq_brief_approval_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    brief_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    user_role: Mapped[str] = mapped_column(String(32), nullable=False)
    user_name: Mapped[str] = mapped_column(String(180), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    brief_version: Mapped["BriefVersion"] = relationship(back_populates="approvals")


class Milestone(Base):
    __tablename__ = "milestones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")  # not_started | in_progress | completed
    target_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="milestones")


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    milestone_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("milestones.id", ondelete="SET NULL"), nullable=True, index=True)
    requirement_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="not_started")  # not_started | in_progress | blocked | under_review | completed
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")  # high | medium | low
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_applicable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_ai_suggested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    customer_visible: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    required_customer_input: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    acceptance_check: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    estimated_effort: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    assumptions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    planned_date: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="tasks")


class TaskDependency(Base):
    __tablename__ = "task_dependencies"
    __table_args__ = (UniqueConstraint("task_id", "depends_on_task_id", name="uq_task_dependency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True)
    depends_on_task_id: Mapped[str] = mapped_column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)


class ProjectComment(Base):
    __tablename__ = "project_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    author_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    author_name: Mapped[str] = mapped_column(String(180), nullable=False)
    author_role: Mapped[str] = mapped_column(String(32), nullable=False)
    parent_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("project_comments.id", ondelete="SET NULL"), nullable=True)
    comment_type: Mapped[str] = mapped_column(String(24), nullable=False, default="comment")  # comment | feedback | private_note
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="shared")  # shared | freelancer_only
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="comments")


class ChangeRequest(Base):
    __tablename__ = "change_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    baseline_brief_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    requested_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    requested_by_name: Mapped[str] = mapped_column(String(180), nullable=False)
    request_text: Mapped[str] = mapped_column(Text, nullable=False)
    classification: Mapped[str] = mapped_column(String(32), nullable=False, default="new_requirement")  # clarification | existing_requirement | new_requirement | modified_requirement | removed_requirement | contradictory_requirement
    impact_explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    affected_deliverables: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    affected_tasks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    affected_milestones: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    decisions_required: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_review")  # pending_review | accepted | rejected | clarification_requested
    reviewer_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    reviewed_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    resulting_brief_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped["Project"] = relationship(back_populates="change_requests")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False, default="update")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class ProjectEmbedding(Base):
    __tablename__ = "project_embeddings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    record_type: Mapped[str] = mapped_column(String(32), nullable=False)  # source_chunk | requirement | answer | comment | brief | task | change_request
    record_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="shared")
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False, default="BAAI/bge-small-en-v1.5 (ONNX)")
    embedding_dim: Mapped[int] = mapped_column(Integer, nullable=False, default=384)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    ip_address: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


Index("ix_project_embeddings_proj_vis", ProjectEmbedding.project_id, ProjectEmbedding.visibility)
Index("ix_requirements_proj_status", Requirement.project_id, Requirement.status)
Index("ix_tasks_proj_status", Task.project_id, Task.status)


# ---------------------------------------------------------------------------
# V4 AlignAI — Expectation Twin & AI Scope Mediator Persistence Tables
# ---------------------------------------------------------------------------
class PerspectiveSubmission(Base):
    __tablename__ = "perspective_submissions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    author_name: Mapped[str] = mapped_column(String(180), nullable=False, default="")
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # customer | freelancer
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")  # draft | submitted
    prompts_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    responses_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    freeform_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class AlignmentRun(Base):
    __tablename__ = "alignment_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_submission_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True)
    freelancer_submission_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True)
    customer_submission_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    freelancer_submission_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stale_reason: Mapped[Optional[str]] = mapped_column(String(240), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    alignment_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score_formula: Mapped[str] = mapped_column(Text, nullable=False, default="")
    score_breakdown: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    critical_mismatches: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    processing_mode: Mapped[str] = mapped_column(String(48), nullable=False, default="deterministic_fallback")
    stage_modes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    findings: Mapped[list["AlignmentFinding"]] = relationship(back_populates="alignment_run", cascade="all, delete-orphan")


class AlignmentFinding(Base):
    __tablename__ = "alignment_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    alignment_run_id: Mapped[str] = mapped_column(String(36), ForeignKey("alignment_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    topic_title: Mapped[str] = mapped_column(String(220), nullable=False)
    customer_statement: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    freelancer_statement: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_evidence_span_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    freelancer_evidence_span_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    original_evidence_quote: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    original_source_code: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    original_evidence_meta_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    alignment_status: Mapped[str] = mapped_column(String(40), nullable=False, default="awaiting_clarification")
    # aligned | partially_aligned | missing_counterpart_confirmation | conflicting | awaiting_clarification | resolved
    disagreement_category: Mapped[str] = mapped_column(String(48), nullable=False, default="different_interpretation")
    exact_difference: Mapped[str] = mapped_column(Text, nullable=False, default="")
    why_it_matters: Mapped[str] = mapped_column(Text, nullable=False, default="")
    impact_level: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")  # high | medium | low
    neutral_options_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    mediation_evidence_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    alignment_run: Mapped["AlignmentRun"] = relationship(back_populates="findings")
    resolutions: Mapped[list["AlignmentResolution"]] = relationship(back_populates="finding", cascade="all, delete-orphan")


class AlignmentResolution(Base):
    __tablename__ = "alignment_resolutions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    finding_id: Mapped[str] = mapped_column(String(36), ForeignKey("alignment_findings.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    customer_submission_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True)
    freelancer_submission_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("perspective_submissions.id", ondelete="SET NULL"), nullable=True)
    resolution_type: Mapped[str] = mapped_column(String(40), nullable=False, default="revised_wording")
    # customer_clarification | freelancer_clarification | revised_wording | explicit_exclusion | deferred_decision | new_scope_request
    proposed_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_references: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    proposed_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    proposed_by_role: Mapped[str] = mapped_column(String(32), nullable=False)
    proposed_by_name: Mapped[str] = mapped_column(String(180), nullable=False)
    customer_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    freelancer_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    customer_approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    freelancer_approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    approval_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_counterpart_approval")
    # pending_counterpart_approval | mutually_approved | rejected | superseded
    applied_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sync_summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    resulting_brief_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    finding: Mapped["AlignmentFinding"] = relationship(back_populates="resolutions")


Index("ix_perspective_proj_role", PerspectiveSubmission.project_id, PerspectiveSubmission.role)
Index("ix_alignment_findings_proj_status", AlignmentFinding.project_id, AlignmentFinding.alignment_status)
Index("ix_alignment_runs_proj_stale", AlignmentRun.project_id, AlignmentRun.is_stale)


# ---------------------------------------------------------------------------
# V7 Improvement 1: BriefDNA — Living Project Knowledge Graph & Cross-Doc Conflicts
# ---------------------------------------------------------------------------
class GraphNode(Base):
    __tablename__ = "graph_nodes"
    __table_args__ = (UniqueConstraint("project_id", "canonical_key", name="uq_graph_node_proj_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    node_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # project | source_document | source_quote | requirement | question | answer |
    # customer_expectation | freelancer_expectation | decision | brief_version | deliverable |
    # acceptance_criterion | task | milestone | scope_change | conflict | delivery_evidence | verification_result
    canonical_key: Mapped[str] = mapped_column(String(160), nullable=False)
    label: Mapped[str] = mapped_column(String(240), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="active")
    entity_ref_type: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    entity_ref_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    verification_state: Mapped[str] = mapped_column(String(24), nullable=False, default="proposed")  # proposed | verified | human_approved
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="shared")  # shared | freelancer_only
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class GraphEdge(Base):
    __tablename__ = "graph_edges"
    __table_args__ = (
        UniqueConstraint("project_id", "source_node_id", "target_node_id", "relation_type", name="uq_graph_edge_unique"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_node_id: Mapped[str] = mapped_column(String(36), ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    target_node_id: Mapped[str] = mapped_column(String(36), ForeignKey("graph_nodes.id", ondelete="CASCADE"), nullable=False, index=True)
    relation_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # SUPPORTED_BY | EXTRACTED_FROM | DEPENDS_ON | CONTRADICTS | CLARIFIES | SUPERSEDES |
    # APPROVED_IN | AFFECTS | IMPLEMENTED_BY | VERIFIED_BY | RELATES_TO | EXCLUDES | RESOLVES
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    verification_state: Mapped[str] = mapped_column(String(24), nullable=False, default="verified")  # proposed | verified | human_approved
    provenance: Mapped[str] = mapped_column(String(64), nullable=False, default="deterministic_sync")
    evidence_quote: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    visibility: Mapped[str] = mapped_column(String(24), nullable=False, default="shared")
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class CrossDocumentConflict(Base):
    __tablename__ = "cross_document_conflicts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    original_requirement_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    original_source_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("source_documents.id", ondelete="SET NULL"), nullable=True)
    new_source_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("source_documents.id", ondelete="SET NULL"), nullable=True)
    conflict_type: Mapped[str] = mapped_column(String(48), nullable=False, default="direct_contradiction")
    # direct_contradiction | quantity_change | deadline_change | budget_change | responsibility_change |
    # conflicting_exclusion | deliverable_removal | criteria_modification | duplicate_requirement | proposed_addition
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="high")  # high | medium | low
    original_quote: Mapped[str] = mapped_column(Text, nullable=False, default="")
    new_quote: Mapped[str] = mapped_column(Text, nullable=False, default="")
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    nli_label: Mapped[str] = mapped_column(String(32), nullable=False, default="neutral")
    nli_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    affected_deliverables_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    resolution_options_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    # open | resolved_keep_original | resolved_accept_new | resolved_merged | dismissed
    resolved_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


# ---------------------------------------------------------------------------
# V7 Improvement 2: Scope Simulator — Isolated What-If Scenarios & CPM Engine
# ---------------------------------------------------------------------------
class ScopeSimulation(Base):
    __tablename__ = "scope_simulations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_by_role: Mapped[str] = mapped_column(String(32), nullable=False, default="freelancer")
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    change_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    baseline_brief_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    baseline_brief_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    baseline_fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    baseline_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="approved_scope")
    # approved_scope | exploratory_draft
    scenario_revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    scenario_content_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    currency: Mapped[str] = mapped_column(String(12), nullable=False, default="USD")
    baseline_task_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    proposed_customer_price_str: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="saved")
    # draft | saved | submitted_for_approval | applied | discarded
    is_stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    stale_reason: Mapped[Optional[str]] = mapped_column(String(240), nullable=True)
    hourly_rate_str: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    hours_per_day_str: Mapped[str] = mapped_column(String(16), nullable=False, default="6.0")
    working_days_per_week: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    baseline_budget_str: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    parsed_changes_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    snapshot_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    assumptions_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    calculation_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    impact_explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    explanation_mode: Mapped[str] = mapped_column(String(48), nullable=False, default="deterministic_fallback")
    resulting_change_request_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("change_requests.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    overrides: Mapped[list["SimulationTaskOverride"]] = relationship(back_populates="simulation", cascade="all, delete-orphan")


class SimulationTaskOverride(Base):
    __tablename__ = "simulation_task_overrides"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    simulation_id: Mapped[str] = mapped_column(String(36), ForeignKey("scope_simulations.id", ondelete="CASCADE"), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(24), nullable=False, default="add")  # add | modify | remove
    target_task_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    task_key: Mapped[str] = mapped_column(String(80), nullable=False)
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    effort_hours_str: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    duration_days_str: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    extra_cost_str: Mapped[str] = mapped_column(String(24), nullable=False, default="0.00")
    depends_on_keys_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    linked_requirement_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    simulation: Mapped["ScopeSimulation"] = relationship(back_populates="overrides")


# ---------------------------------------------------------------------------
# V7 Improvement 3: DoneProof — Delivery Verification & Explicit Human Acceptance
# ---------------------------------------------------------------------------
class AcceptanceCriterion(Base):
    __tablename__ = "acceptance_criteria"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    brief_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    requirement_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    criterion_code: Mapped[str] = mapped_column(String(24), nullable=False, default="AC-001")
    title: Mapped[str] = mapped_column(String(220), nullable=False)
    expected_behavior: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="functionally_testable")
    # machine_verifiable | document_verifiable | screenshot_verifiable | functionally_testable |
    # subjective | human_review_required | currently_unverifiable
    verification_method: Mapped[str] = mapped_column(String(32), nullable=False, default="semantic_nli")
    # playwright_browser | http_dom | semantic_nli | document_check | human_review
    required_evidence: Mapped[str] = mapped_column(Text, nullable=False, default="")
    structured_spec_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    approved_brief_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    criterion_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_approved_baseline: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_proposal: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    freelancer_approved_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    customer_approved_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    human_review_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # approved | rejected | waived
    human_review_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    human_reviewed_by_name: Mapped[Optional[str]] = mapped_column(String(180), nullable=True)
    human_reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class DeliveryEvidence(Base):
    __tablename__ = "delivery_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    uploaded_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    uploaded_by_role: Mapped[str] = mapped_column(String(32), nullable=False, default="freelancer")
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False, default="text")
    # text | document | screenshot | image | website_url | project_file
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    content_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    mime_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    linked_requirement_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    linked_criterion_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    processing_status: Mapped[str] = mapped_column(String(32), nullable=False, default="ok")
    extraction_warnings_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class VerificationRun(Base):
    __tablename__ = "verification_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    brief_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    triggered_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    target_url: Mapped[Optional[str]] = mapped_column(String(2048), nullable=True)
    approved_brief_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    criterion_set_fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    evidence_set_fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    method_version: Mapped[str] = mapped_column(String(32), nullable=False, default="v9.0")
    worker_execution_id: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    # queued | preparing | running | completed | partially_completed | failed | timed_out | cancelled | provider_unavailable
    browser_engine_used: Mapped[str] = mapped_column(String(64), nullable=False, default="semantic_only")
    # remote_playwright_worker | cloudflare_browser_rendering | playwright_chromium | http_dom_structural | semantic_only | provider_unavailable
    criterion_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    evidence_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    requested_methods_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    screenshots_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    limitations_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    results: Mapped[list["VerificationResult"]] = relationship(back_populates="run", cascade="all, delete-orphan")


class VerificationResult(Base):
    __tablename__ = "verification_results"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    run_id: Mapped[str] = mapped_column(String(36), ForeignKey("verification_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_id: Mapped[str] = mapped_column(String(36), ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("requirements.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="insufficient_evidence")
    # verified | failed | partially_verified | insufficient_evidence | human_review_required | verification_unavailable
    verification_method: Mapped[str] = mapped_column(String(32), nullable=False, default="semantic_nli")
    supporting_evidence_ids_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    observed_result: Mapped[str] = mapped_column(Text, nullable=False, default="")
    expected_condition: Mapped[str] = mapped_column(Text, nullable=False, default="")
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")
    limitations: Mapped[str] = mapped_column(Text, nullable=False, default="")
    corrective_action: Mapped[str] = mapped_column(Text, nullable=False, default="")
    browser_checks_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    nli_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    nli_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    run: Mapped["VerificationRun"] = relationship(back_populates="results")


class ProjectAcceptance(Base):
    __tablename__ = "project_acceptances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    brief_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    verification_run_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("verification_runs.id", ondelete="SET NULL"), nullable=True)
    accepted_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    accepted_by_role: Mapped[str] = mapped_column(String(32), nullable=False)
    accepted_by_name: Mapped[str] = mapped_column(String(180), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False, default="accepted")  # accepted | revisions_requested
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    unverified_acknowledged: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_brief_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    waiver_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    waivers_json: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    blocking_summary_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AcceptanceWaiver(Base):
    """V9 Mutual Waiver record — waiving any failed/unverified contractual criterion requires BOTH roles."""
    __tablename__ = "acceptance_waivers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    criterion_id: Mapped[str] = mapped_column(String(36), ForeignKey("acceptance_criteria.id", ondelete="CASCADE"), nullable=False, index=True)
    brief_version_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("brief_versions.id", ondelete="SET NULL"), nullable=True)
    approved_brief_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    verification_run_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("verification_runs.id", ondelete="SET NULL"), nullable=True)
    requested_by_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    requested_by_role: Mapped[str] = mapped_column(String(32), nullable=False)
    requested_by_name: Mapped[str] = mapped_column(String(180), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    freelancer_approved_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    customer_approved_by_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending_counterpart")
    # pending_counterpart | mutually_approved | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


Index("ix_graph_nodes_proj_type", GraphNode.project_id, GraphNode.node_type)
Index("ix_graph_edges_proj_rel", GraphEdge.project_id, GraphEdge.relation_type)
Index("ix_cross_doc_conflicts_proj_status", CrossDocumentConflict.project_id, CrossDocumentConflict.status)
Index("ix_scope_simulations_proj_status", ScopeSimulation.project_id, ScopeSimulation.status)
Index("ix_verification_results_run_status", VerificationResult.run_id, VerificationResult.status)
Index("ix_acceptance_waivers_proj_crit", AcceptanceWaiver.project_id, AcceptanceWaiver.criterion_id)
