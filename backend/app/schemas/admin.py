from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class LLMSettingsIn(BaseModel):
    provider: Literal["none", "anthropic", "openai", "ollama"]
    model: str = Field(default="", max_length=200)
    auth_mode: Literal["api_key", "account"] = "api_key"
    api_key: str | None = Field(default=None, max_length=4096)  # omitted or empty: keep the stored key
    base_url: HttpUrl | None = None
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"


class LLMSettingsOut(BaseModel):
    source: Literal["settings", "environment"]
    provider: str
    model: str
    auth_mode: str
    key_set: bool
    key_hint: str
    base_url: str | None
    effort: str
    updated_at: datetime | None
    updated_by: str | None


class PersonalKeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=4096)


class PersonalKeyOut(BaseModel):
    key_set: bool
    key_hint: str
    updated_at: datetime | None


class LLMTestOut(BaseModel):
    ok: bool
    provider: str
    model: str
    latency_ms: int
    message: str
