"""Gaps, test suites and test cases (versioned), bug reports and attachments."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, IdMixin, TimestampMixin

GAP_CATEGORIES = (
    "missing_requirement", "missing_validation", "missing_ui_state", "missing_error_handling",
    "inconsistent_requirement", "conflicting_rule", "missing_edge_case", "cross_module_impact",
    "security_permission", "workflow_gap", "data_consistency",
)  # fmt: skip
GAP_STATUSES = ("open", "under_review", "accepted", "rejected", "resolved")
PRIORITIES = ("critical", "high", "medium", "low")
TEST_TYPES = (
    "positive", "negative", "boundary", "equivalence", "edge_case", "ui", "functional", "api", "integration",
    "regression", "permission", "cross_module",
)  # fmt: skip
REVIEW_STATUSES = ("draft", "approved", "rejected")
SEVERITIES = ("blocker", "critical", "major", "minor", "trivial")
BUG_PRIORITIES = ("P0", "P1", "P2", "P3")
BUG_STATUSES = ("generating", "draft", "final", "failed")


def _project_fk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)


def _user_fk(nullable: bool = False) -> Any:
    return mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=nullable)


def _module_fk() -> Mapped[uuid.UUID | None]:
    return mapped_column(UUID(as_uuid=True), ForeignKey("modules.id", ondelete="SET NULL"))


def _json_list() -> Any:
    return mapped_column(JSONB, nullable=False, default=list, server_default="[]")


class GapAnalysis(IdMixin, Base):
    """One gap-analysis run: its scope, job and outcome summary."""

    __tablename__ = "gap_analyses"

    project_id: Mapped[uuid.UUID] = _project_fk()
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"))
    scope: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Gap(IdMixin, TimestampMixin, Base):
    __tablename__ = "gaps"

    project_id: Mapped[uuid.UUID] = _project_fk()
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    analysis_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gap_analyses.id", ondelete="SET NULL")
    )
    module_id: Mapped[uuid.UUID | None] = _module_fk()
    feature: Mapped[str | None] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    impact: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    suggestion: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), nullable=False)
    basis: Mapped[str] = mapped_column(String(16), nullable=False)  # confirmed | assumption
    evidence: Mapped[list[dict[str, Any]]] = _json_list()
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", server_default="open")
    resolution_note: Mapped[str | None] = mapped_column(Text)
    possible_duplicate_of: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("gaps.id", ondelete="SET NULL")
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_generations.id", ondelete="SET NULL")
    )
    reviewed_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = _user_fk()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_gaps_project_key", "project_id", "key", unique=True),
        Index("ix_gaps_project_status", "project_id", "status"),
        CheckConstraint(f"category IN {GAP_CATEGORIES}", name="category_valid"),
        CheckConstraint(f"status IN {GAP_STATUSES}", name="status_valid"),
        CheckConstraint(f"priority IN {PRIORITIES}", name="priority_valid"),
        CheckConstraint("basis IN ('confirmed', 'assumption')", name="basis_valid"),
        CheckConstraint("jsonb_array_length(evidence) > 0", name="evidence_required"),
    )


class TestSuite(IdMixin, TimestampMixin, Base):
    __tablename__ = "test_suites"

    project_id: Mapped[uuid.UUID] = _project_fk()
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    created_by: Mapped[uuid.UUID] = _user_fk()

    __table_args__ = (Index("uq_test_suites_project_name", "project_id", func.lower(name), unique=True),)


class TestCase(IdMixin, TimestampMixin, Base):
    """Stable identity of a test case (TC_001). Content lives in immutable versions."""

    __tablename__ = "test_cases"

    project_id: Mapped[uuid.UUID] = _project_fk()
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    suite_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("test_suites.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", server_default="draft")
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_case_versions.id", use_alter=True, ondelete="SET NULL", name="fk_test_cases_current_version"),
    )
    current_version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("test_case_versions.id", use_alter=True, ondelete="SET NULL", name="fk_test_cases_approved_version"),
    )
    possible_duplicate_of: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("test_cases.id", ondelete="SET NULL")
    )
    reviewed_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _user_fk()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_test_cases_project_key", "project_id", "key", unique=True),
        Index("ix_test_cases_project_status", "project_id", "status"),
        CheckConstraint(f"status IN {REVIEW_STATUSES}", name="status_valid"),
    )


class TestCaseVersion(IdMixin, Base):
    __tablename__ = "test_case_versions"

    test_case_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("test_cases.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = _project_fk()
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    module_id: Mapped[uuid.UUID | None] = _module_fk()
    title: Mapped[str] = mapped_column(String(400), nullable=False)
    expected_result: Mapped[str] = mapped_column(Text, nullable=False)
    test_type: Mapped[str] = mapped_column(String(16), nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium", server_default="medium")
    user_role: Mapped[str | None] = mapped_column(String(120))
    preconditions: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    steps: Mapped[list[str]] = _json_list()
    source_refs: Mapped[list[dict[str, Any]]] = _json_list()
    origin: Mapped[str] = mapped_column(String(16), nullable=False)  # ai | manual | edit
    confidence: Mapped[str | None] = mapped_column(String(16))
    change_reason: Mapped[str | None] = mapped_column(String(500))
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_generations.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("uq_test_case_versions_case_version", "test_case_id", "version", unique=True),
        Index("ix_test_case_versions_project_module", "project_id", "module_id"),
        CheckConstraint(f"test_type IN {TEST_TYPES}", name="type_valid"),
        CheckConstraint(f"priority IN {PRIORITIES}", name="priority_valid"),
        CheckConstraint("title LIKE 'Verify that %'", name="title_format"),
    )


class BugReport(IdMixin, TimestampMixin, Base):
    """A bug report: what the reporter typed, and the fields the AI generated from it."""

    __tablename__ = "bug_reports"

    project_id: Mapped[uuid.UUID] = _project_fk()
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="generating", server_default="generating")
    style: Mapped[str] = mapped_column(
        String(16), nullable=False, default="professional", server_default="professional"
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    module_id: Mapped[uuid.UUID | None] = _module_fk()
    platform: Mapped[str | None] = mapped_column(String(80))
    device: Mapped[str | None] = mapped_column(String(200))
    reported_actual: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    reported_notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    # Generated (and later edited) fields
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    environment: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    preconditions: Mapped[list[dict[str, Any]]] = _json_list()  # [{text, basis}]
    steps: Mapped[list[dict[str, Any]]] = _json_list()  # [{text, basis}]
    expected_result: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    actual_result: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    severity: Mapped[str | None] = mapped_column(String(16))
    priority: Mapped[str | None] = mapped_column(String(4))
    suggested_root_cause: Mapped[str | None] = mapped_column(Text)
    needs_confirmation: Mapped[list[str]] = _json_list()
    source_refs: Mapped[list[dict[str, Any]]] = _json_list()
    error: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"))
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_generations.id", ondelete="SET NULL")
    )
    created_by: Mapped[uuid.UUID] = _user_fk()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_bug_reports_project_key", "project_id", "key", unique=True),
        Index("ix_bug_reports_project_created", "project_id", "created_at"),
        CheckConstraint(f"status IN {BUG_STATUSES}", name="status_valid"),
        CheckConstraint("style IN ('professional', 'bug_report')", name="style_valid"),
        CheckConstraint(f"severity IS NULL OR severity IN {SEVERITIES}", name="severity_valid"),
        CheckConstraint(f"priority IS NULL OR priority IN {BUG_PRIORITIES}", name="priority_valid"),
    )


class Attachment(IdMixin, Base):
    """Evidence files (screenshots, recordings) attached to a bug report."""

    __tablename__ = "attachments"

    project_id: Mapped[uuid.UUID] = _project_fk()
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    created_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_attachments_entity", "entity_type", "entity_id"),)
