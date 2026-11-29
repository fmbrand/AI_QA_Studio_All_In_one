"""Request bodies for Phase 4 (environments, scripts, runs, explore sessions)."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class CaptureIn(BaseModel):
    screenshot: Literal["off", "on", "only-on-failure"] = "only-on-failure"
    trace: Literal["off", "on", "retain-on-failure"] = "retain-on-failure"
    video: Literal["off", "on", "retain-on-failure"] = "off"


class EnvironmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=8, max_length=2000)
    allowed_hosts: list[str] = Field(default_factory=list, max_length=20)
    capture: CaptureIn = Field(default_factory=CaptureIn)
    secrets: dict[str, str] = Field(default_factory=dict, max_length=20, description="E2E_* name → value")


class EnvironmentUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    base_url: str | None = Field(default=None, min_length=8, max_length=2000)
    allowed_hosts: list[str] | None = Field(default=None, max_length=20)
    capture: CaptureIn | None = None
    secrets: dict[str, str | None] | None = Field(default=None, max_length=20, description="null removes a secret")


class AuthorizeIn(BaseModel):
    authorized: bool


class FileIn(BaseModel):
    path: str = Field(min_length=4, max_length=200)
    content: str = Field(max_length=100_000)


class ScriptIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    test_case_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    files: list[FileIn] = Field(min_length=1, max_length=40)


class ScriptUpdateIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    files: list[FileIn] | None = Field(default=None, min_length=1, max_length=40)
    change_reason: str | None = Field(default=None, max_length=500)


class GenerateScriptsIn(BaseModel):
    test_case_ids: list[uuid.UUID] = Field(min_length=1, max_length=30)
    environment_id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=200)
    instructions: str | None = Field(default=None, max_length=2000)


class RejectIn(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


class ExecuteIn(BaseModel):
    script_id: uuid.UUID
    environment_id: uuid.UUID


class ExploreIn(BaseModel):
    environment_id: uuid.UUID
    start_path: str = Field(default="/", max_length=500)
    goal: str = Field(min_length=5, max_length=1000)
