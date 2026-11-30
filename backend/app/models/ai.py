import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, IdMixin, TimestampMixin

LLM_PROVIDERS = ("none", "anthropic", "openai", "ollama")
LLM_AUTH_MODES = ("api_key", "account")


class AIPromptVersion(IdMixin, Base):
    """A prompt template version as it shipped in code. Registered on first use."""

    __tablename__ = "ai_prompt_versions"

    task: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    template_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("task", "version", "template_hash", name="uq_ai_prompt_versions_task"),)


class AIGeneration(IdMixin, Base):
    """One model call: what was asked, with which prompt version and context, and what it cost."""

    __tablename__ = "ai_generations"

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE")
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="SET NULL"))
    task: Mapped[str] = mapped_column(String(64), nullable=False)
    prompt_version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_prompt_versions.id"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)  # succeeded | failed | invalid_output
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    provider_request_id: Mapped[str | None] = mapped_column(String(120))
    retrieved_chunk_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list,
                                                           server_default="[]")  # fmt: skip
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("ix_ai_generations_project_created", "project_id", "created_at"),)


class LLMSetting(IdMixin, TimestampMixin, Base):
    """The language model the whole installation uses, set by a super admin. One row; overrides the environment."""

    __tablename__ = "llm_settings"

    singleton: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    model: Mapped[str] = mapped_column(String(200), nullable=False, default="", server_default="")
    # api_key: the stored key. account (Anthropic): the account signed in on the server with `ant auth login`.
    auth_mode: Mapped[str] = mapped_column(String(16), nullable=False, default="api_key", server_default="api_key")
    api_key_encrypted: Mapped[str | None] = mapped_column(Text)  # never returned
    key_hint: Mapped[str] = mapped_column(String(8), nullable=False, default="", server_default="")
    base_url: Mapped[str | None] = mapped_column(String(2048))
    effort: Mapped[str] = mapped_column(String(8), nullable=False, default="high", server_default="high")
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    __table_args__ = (
        UniqueConstraint("singleton", name="uq_llm_settings_singleton"),
        CheckConstraint("singleton", name="singleton_true"),
        CheckConstraint(f"provider IN {LLM_PROVIDERS}", name="provider_valid"),
        CheckConstraint(f"auth_mode IN {LLM_AUTH_MODES}", name="auth_mode_valid"),
    )


class UserAIKey(IdMixin, TimestampMixin, Base):
    """A user's own Anthropic API key. AI tasks that user starts run on it (and bill to their account)."""

    __tablename__ = "user_ai_keys"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    api_key_encrypted: Mapped[str] = mapped_column(Text, nullable=False)  # never returned
    key_hint: Mapped[str] = mapped_column(String(8), nullable=False)
