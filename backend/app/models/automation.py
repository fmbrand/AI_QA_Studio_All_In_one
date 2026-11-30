"""Phase 4: test environments, automation scripts (versioned), sandbox runs and results, MCP explore sessions."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, IdMixin, TimestampMixin
from app.models.qa import REVIEW_STATUSES, _json_list, _project_fk, _user_fk

RUN_STATUSES = ("queued", "running", "passed", "failed", "error", "cancelled")
RESULT_STATUSES = ("passed", "failed", "timedOut", "skipped", "interrupted", "flaky")
EXPLORE_STATUSES = ("queued", "running", "awaiting_approval", "completed", "failed", "cancelled")
ACTION_STATUSES = ("executed", "failed", "pending", "approved", "rejected", "blocked", "expired")


class TestEnvironment(IdMixin, TimestampMixin, Base):
    """Where scripts may run. Only an admin can authorize one, and any change to where it points revokes that."""

    __tablename__ = "test_environments"
    __test__ = False  # not a pytest class, despite the name

    project_id: Mapped[uuid.UUID] = _project_fk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    base_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    allowed_hosts: Mapped[list[str]] = _json_list()
    secret_names: Mapped[list[str]] = _json_list()
    secrets_encrypted: Mapped[str | None] = mapped_column(Text)  # Fernet JSON {name: value}; never returned
    capture: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    authorized_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    authorized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_by: Mapped[uuid.UUID] = _user_fk()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("uq_test_environments_project_name", "project_id", func.lower(name), unique=True),)


class AutomationScript(IdMixin, TimestampMixin, Base):
    """Stable identity of a Playwright suite (AUTO-001) generated from approved test cases."""

    __tablename__ = "automation_scripts"

    project_id: Mapped[uuid.UUID] = _project_fk()
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", server_default="draft")
    test_case_ids: Mapped[list[str]] = _json_list()
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "automation_script_versions.id",
            use_alter=True,
            ondelete="SET NULL",
            name="fk_automation_scripts_current_version",
        ),
    )
    current_version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    approved_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "automation_script_versions.id",
            use_alter=True,
            ondelete="SET NULL",
            name="fk_automation_scripts_approved_version",
        ),
    )
    reviewed_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _user_fk()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("uq_automation_scripts_project_key", "project_id", "key", unique=True),
        CheckConstraint(f"status IN {REVIEW_STATUSES}", name="status_valid"),
    )


class AutomationScriptVersion(IdMixin, Base):
    """Immutable script content: the files of one suite, plus what the safety check found in them."""

    __tablename__ = "automation_script_versions"

    script_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("automation_scripts.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = _project_fk()
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    files: Mapped[list[dict[str, str]]] = _json_list()
    violations: Mapped[list[dict[str, str]]] = _json_list()
    assumptions: Mapped[list[str]] = _json_list()
    test_case_versions: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    explanation: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    origin: Mapped[str] = mapped_column(String(16), nullable=False)
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_generations.id", ondelete="SET NULL")
    )
    change_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("uq_automation_script_versions_script_version", "script_id", "version", unique=True),
        CheckConstraint("origin IN ('ai', 'manual', 'edit')", name="origin_valid"),
    )


class AutomationRun(IdMixin, TimestampMixin, Base):
    """One sandbox execution of an approved script version against an authorized environment."""

    __tablename__ = "automation_runs"

    project_id: Mapped[uuid.UUID] = _project_fk()
    key: Mapped[str] = mapped_column(String(20), nullable=False)
    script_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("automation_scripts.id", ondelete="CASCADE"), nullable=False
    )
    script_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("automation_script_versions.id"), nullable=False
    )
    environment_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("test_environments.id"))
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="sandbox", server_default="sandbox")
    ci_url: Mapped[str | None] = mapped_column(String(500))  # where a CI-reported run lives
    commit_sha: Mapped[str | None] = mapped_column(String(64))
    ci_environment: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", server_default="queued")
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"))
    totals: Mapped[dict[str, int]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    exit_code: Mapped[int | None] = mapped_column(Integer)
    log: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    triggered_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)  # null for CI-reported runs

    __table_args__ = (
        Index("uq_automation_runs_project_key", "project_id", "key", unique=True),
        Index("ix_automation_runs_project_created", "project_id", "created_at"),
        CheckConstraint(f"status IN {RUN_STATUSES}", name="status_valid"),
        CheckConstraint("source IN ('sandbox', 'ci')", name="source_valid"),
        CheckConstraint("source = 'ci' OR environment_id IS NOT NULL", name="sandbox_has_environment"),
    )


class AutomationResult(IdMixin, Base):
    """One test in a run, with its artifacts and, on request, the AI's failure analysis."""

    __tablename__ = "automation_results"

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("automation_runs.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = _project_fk()
    test_case_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("test_cases.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    file: Mapped[str] = mapped_column(String(300), nullable=False, default="", server_default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    error_stack: Mapped[str | None] = mapped_column(Text)
    artifacts: Mapped[list[dict[str, Any]]] = _json_list()
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    analysis_generation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_generations.id", ondelete="SET NULL")
    )
    bug_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("bug_reports.id", ondelete="SET NULL")
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    __table_args__ = (
        Index("ix_automation_results_run", "run_id", "position"),
        CheckConstraint(f"status IN {RESULT_STATUSES}", name="status_valid"),
    )


class ExploreSession(IdMixin, TimestampMixin, Base):
    """An AI agent driving a sandboxed browser through Playwright MCP to learn a page and its locators."""

    __tablename__ = "explore_sessions"

    project_id: Mapped[uuid.UUID] = _project_fk()
    environment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("test_environments.id"), nullable=False
    )
    start_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued", server_default="queued")
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"))
    steps: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    findings: Mapped[list[dict[str, Any]]] = _json_list()
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _user_fk()

    __table_args__ = (
        Index("ix_explore_sessions_project_created", "project_id", "created_at"),
        CheckConstraint(f"status IN {EXPLORE_STATUSES}", name="status_valid"),
    )


class ExploreAction(IdMixin, Base):
    """Audit log of every MCP tool call the agent asked for, including the ones a person approved or refused."""

    __tablename__ = "explore_actions"

    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("explore_sessions.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = _project_fk()
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    tool: Mapped[str] = mapped_column(String(80), nullable=False)
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    reason: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    needs_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    result: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    decided_by: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("uq_explore_actions_session_seq", "session_id", "seq", unique=True),
        CheckConstraint(f"status IN {ACTION_STATUSES}", name="status_valid"),
    )
