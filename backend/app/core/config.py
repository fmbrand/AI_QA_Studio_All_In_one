"""Application settings, loaded from environment variables (and a .env file in development)."""

import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_WEAK_SECRETS = {"", "change-me", "changeme", "secret"}
_DEV_SECRET = secrets.token_urlsafe(48)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://postgres@127.0.0.1:5434/ai_qa_studio"

    # Auth
    jwt_secret: str = Field(default="", min_length=0)
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    cookie_secure: bool = False
    max_failed_logins: int = 10
    lockout_minutes: int = 15
    login_rate_limit_per_minute: int = 5

    # HTTP
    cors_origins: list[str] = ["http://localhost:3000"]

    # Storage
    storage_driver: Literal["local"] = "local"
    storage_local_dir: Path = Path("./storage")
    max_upload_mb: int = 25
    max_video_mb: int = 200  # bug-report screen recordings
    signed_url_seconds: int = 300

    # Worker
    worker_poll_seconds: float = 1.0
    # Above the slowest model call (timeout x retries), or a busy job looks stuck and runs twice.
    job_stale_minutes: int = 30
    job_max_attempts: int = 3

    # AI: language model. "none" keeps AI features switched off (the app explains why).
    llm_provider: Literal["none", "anthropic", "openai", "ollama"] = "none"
    anthropic_api_key: SecretStr | None = None  # falls back to the SDK's own credential lookup
    anthropic_model: str = "claude-opus-5-5"
    anthropic_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    openai_api_key: SecretStr | None = None
    openai_model: str = ""
    ollama_base_url: str = "http://localhost:11434/v1"
    ollama_model: str = ""
    llm_max_output_tokens: int = 16000
    llm_timeout_seconds: float = 300.0

    # AI: embeddings for semantic search. "hash" is a deterministic test double, refused in production.
    embedding_provider: Literal["fastembed", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_cache_dir: Path | None = None

    # Secrets stored in the database (Figma tokens) are encrypted with this Fernet key.
    # Generate one: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    encryption_key: SecretStr | None = None
    figma_api_url: str = "https://api.figma.com"

    # Automation sandbox (Phase 4): AI-written scripts only ever run inside a throwaway container.
    sandbox_engine: Literal["none", "podman", "docker"] = "none"
    sandbox_image: str = "aiqa-playwright-runner:1.65.1"
    sandbox_timeout_seconds: int = 900
    sandbox_memory: str = "2g"
    sandbox_cpus: str = "2"
    # How a container reaches services on the host when an environment points at localhost.
    sandbox_host_alias: str = "host.containers.internal"
    explore_max_steps: int = 25
    # Phase 5: GitHub. RUNNER_DIR holds automation/playwright's support files (set in the Docker image).
    github_api_url: str = "https://api.github.com"
    runner_dir: Path | None = None
    explore_approval_timeout_seconds: int = 600

    # Context engine
    tesseract_cmd: str | None = None  # auto-detected when unset
    ocr_languages: str = "eng"
    chunk_size_chars: int = 1200
    chunk_overlap_chars: int = 200
    extraction_window_chars: int = 24000

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str) and not value.startswith("["):
            return [o.strip() for o in value.split(",") if o.strip()]
        return value

    def check_secrets(self) -> None:
        if self.environment == "production" and (self.jwt_secret in _WEAK_SECRETS or len(self.jwt_secret) < 32):
            raise RuntimeError("JWT_SECRET must be set to a random string of at least 32 characters")
        if self.environment == "production" and self.embedding_provider == "hash":
            raise RuntimeError("EMBEDDING_PROVIDER=hash is a test double and cannot be used in production")

    @property
    def effective_jwt_secret(self) -> str:
        if self.jwt_secret:
            return self.jwt_secret
        if self.environment == "production":
            raise RuntimeError("JWT_SECRET is required in production")
        return _DEV_SECRET  # random per process: tokens never verify against a value published in this repo

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.check_secrets()
    return settings
