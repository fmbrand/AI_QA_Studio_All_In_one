"""Request bodies for Phase 5 (impact, comments, assignments, GitHub, CI tokens)."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

EntityType = Literal["requirement", "gap", "test_case", "bug_report", "automation_script", "design_screen"]


class ImpactIn(BaseModel):
    from_version: int | None = Field(default=None, ge=1, description="Defaults to the approved (or previous) version")


class DecisionIn(BaseModel):
    action: Literal["keep", "obsolete", "dismiss", "apply", "create"]


class CommentIn(BaseModel):
    entity_type: EntityType
    entity_id: uuid.UUID
    body: str = Field(min_length=1, max_length=5000)
    mentions: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class CommentEditIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


class AssignIn(BaseModel):
    entity_type: EntityType
    entity_id: uuid.UUID
    assignee_id: uuid.UUID | None


class GitHubConnectIn(BaseModel):
    token: str = Field(min_length=20, max_length=500, description="Fine-grained personal access token")
    repository: str = Field(min_length=3, max_length=200, description="owner/name")
    base_branch: str | None = Field(default=None, max_length=200)
    path: str = Field(default="e2e", max_length=200)


class CITokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
