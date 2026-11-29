import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, IdMixin, TimestampMixin

SCREEN_STATUSES = ("pending", "analyzing", "draft", "approved", "failed")
COMPONENT_BASIS = ("observed", "inferred", "unknown")
COMPONENT_TYPES = (
    "input", "button", "dropdown", "date_picker", "checkbox", "radio", "toggle", "table", "list", "card",
    "modal", "bottom_sheet", "navigation", "tab", "text", "image", "link", "other",
)  # fmt: skip


class FigmaConnection(IdMixin, TimestampMixin, Base):
    """One Figma personal access token per project, encrypted at rest and never returned by the API."""

    __tablename__ = "figma_connections"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    token_encrypted: Mapped[str] = mapped_column(Text, nullable=False)
    figma_handle: Mapped[str] = mapped_column(String(200), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)


class FigmaFile(IdMixin, TimestampMixin, Base):
    """A Figma file added to a project, with its pages and top-level frames as last fetched."""

    __tablename__ = "figma_files"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    file_key: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    last_modified: Mapped[str | None] = mapped_column(String(40))
    frames: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)

    __table_args__ = (UniqueConstraint("project_id", "file_key", name="uq_figma_files_project_key"),)


class DesignScreen(IdMixin, TimestampMixin, Base):
    """One screen (uploaded screenshot or rendered Figma frame) and its AI analysis."""

    __tablename__ = "design_screens"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    module_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("modules.id", ondelete="SET NULL")
    )
    source: Mapped[str] = mapped_column(String(16), nullable=False)  # upload | figma
    figma_file_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("figma_files.id", ondelete="SET NULL")
    )
    figma_node_id: Mapped[str | None] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending", server_default="pending")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    states: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict, server_default="{}")
    flows: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    open_questions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    error: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    ai_generation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_generations.id", ondelete="SET NULL")
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(f"status IN {SCREEN_STATUSES}", name="status_valid"),
        CheckConstraint("source IN ('upload', 'figma')", name="source_valid"),
        Index("ix_design_screens_project_position", "project_id", "position"),
    )


class DesignComponent(IdMixin, Base):
    """A UI element on a screen. `basis` separates what is visible from what is inferred or unknown."""

    __tablename__ = "design_components"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    screen_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("design_screens.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    type: Mapped[str] = mapped_column(String(24), nullable=False)
    basis: Mapped[str] = mapped_column(String(16), nullable=False)
    expected_behavior: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default="")
    user_actions: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    validations: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    edge_cases: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    missing_information: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")

    __table_args__ = (
        CheckConstraint(f"basis IN {COMPONENT_BASIS}", name="basis_valid"),
        CheckConstraint(f"type IN {COMPONENT_TYPES}", name="type_valid"),
    )
