"""Phase 5: change impact analyses, team collaboration (comments, assignments, notifications) and GitHub."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, IdMixin, TimestampMixin
from app.models.qa import _json_list, _project_fk, _user_fk

ENTITY_TYPES = ("requirement", "gap", "test_case", "bug_report", "automation_script", "design_screen")
IMPACT_STATUSES = ("ready", "suggesting", "failed", "closed")
NOTIFICATION_KINDS = ("mention", "assignment", "comment")


class ImpactAnalysis(IdMixin, TimestampMixin, Base):
    """What a requirement change touches, and the updates suggested for review. Nothing is applied silently."""

    __tablename__ = "impact_analyses"

    project_id: Mapped[uuid.UUID] = _project_fk()
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("requirements.id", ondelete="CASCADE"), nullable=False
    )
    from_version: Mapped[int] = mapped_column(Integer, nullable=False)
    to_version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready", server_default="ready")
    impact: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    suggestions: Mapped[list[dict[str, Any]]] = _json_list()
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"))
    error: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID] = _user_fk()

    __table_args__ = (
        Index("ix_impact_analyses_requirement", "requirement_id", "created_at"),
        CheckConstraint(f"status IN {IMPACT_STATUSES}", name="status_valid"),
    )


class Comment(IdMixin, Base):
    __tablename__ = "comments"

    project_id: Mapped[uuid.UUID] = _project_fk()
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    author_id: Mapped[uuid.UUID] = _user_fk()
    body: Mapped[str] = mapped_column(Text, nullable=False)
    mentions: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("ix_comments_entity", "entity_type", "entity_id", "created_at"),
        CheckConstraint(f"entity_type IN {ENTITY_TYPES}", name="entity_type_valid"),
    )


class Assignment(IdMixin, Base):
    """Who should review an artifact; at most one reviewer per artifact."""

    __tablename__ = "assignments"

    project_id: Mapped[uuid.UUID] = _project_fk()
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    assignee_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    assigned_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("uq_assignments_entity", "entity_type", "entity_id", unique=True),
        Index("ix_assignments_assignee", "assignee_id"),
        CheckConstraint(f"entity_type IN {ENTITY_TYPES}", name="entity_type_valid"),
    )


class Notification(IdMixin, Base):
    __tablename__ = "notifications"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    project_id: Mapped[uuid.UUID] = _project_fk()
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = _user_fk(nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())

    __table_args__ = (
        Index("ix_notifications_user_created", "user_id", "created_at"),
        CheckConstraint(f"kind IN {NOTIFICATION_KINDS}", name="kind_valid"),
    )


class GitHubConnection(IdMixin, TimestampMixin, Base):
    """One repository per project, reached with a fine-grained token that is stored encrypted."""

    __tablename__ = "github_connections"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    repository: Mapped[str] = mapped_column(String(200), nullable=False)  # owner/name
    base_branch: Mapped[str] = mapped_column(String(200), nullable=False)
    path: Mapped[str] = mapped_column(String(200), nullable=False, default="e2e", server_default="e2e")
    token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    github_login: Mapped[str | None] = mapped_column(String(200))
    connected_by: Mapped[uuid.UUID] = _user_fk()


class GitHubPush(IdMixin, Base):
    """A script version pushed to GitHub as a pull request."""

    __tablename__ = "github_pushes"

    project_id: Mapped[uuid.UUID] = _project_fk()
    script_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("automation_scripts.id", ondelete="CASCADE"), nullable=False
    )
    script_version: Mapped[int] = mapped_column(Integer, nullable=False)
    branch: Mapped[str] = mapped_column(String(250), nullable=False)
    commit_sha: Mapped[str] = mapped_column(String(64), nullable=False)
    pr_number: Mapped[int | None] = mapped_column(Integer)
    pr_url: Mapped[str | None] = mapped_column(String(500))
    created_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CIToken(IdMixin, Base):
    """Lets a CI pipeline report results for one project. Only the hash is stored; the token is shown once."""

    __tablename__ = "ci_tokens"

    project_id: Mapped[uuid.UUID] = _project_fk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_by: Mapped[uuid.UUID] = _user_fk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
