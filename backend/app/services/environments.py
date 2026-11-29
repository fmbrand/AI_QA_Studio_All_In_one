"""Test environments: where automation may run, with encrypted E2E_* secrets and admin authorization."""

import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.errors import AppError, not_found
from app.integrations.sandbox import container_url
from app.models import TestEnvironment, User
from app.repositories.access import ProjectAccess
from app.services import activity
from app.services.projects import ensure_active, require_version

SECRET_NAME = re.compile(r"^E2E_[A-Z0-9_]{1,60}$")
RESERVED = {
    "E2E_BASE_URL",
    "E2E_ALLOWED_HOSTS",
    "E2E_SCREENSHOT",
    "E2E_TRACE",
    "E2E_VIDEO",
    "E2E_TEST_TIMEOUT_MS",
    "E2E_IGNORE_HTTPS_ERRORS",
}
CAPTURE_DEFAULTS = {"screenshot": "only-on-failure", "trace": "retain-on-failure", "video": "off"}
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9\-.]{0,251}[a-z0-9])?$")


def _validate_url(url: str) -> str:
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise AppError(422, "invalid_url", "The base URL must be an http(s) address")
    if parts.username or parts.password:
        raise AppError(422, "invalid_url", "Put credentials in secrets, not in the URL")
    return url.strip().rstrip("/")


def _validate_hosts(hosts: list[str]) -> list[str]:
    clean = sorted({h.strip().lower() for h in hosts if h.strip()})
    bad = [h for h in clean if not HOST_RE.match(h)]
    if bad:
        raise AppError(422, "invalid_host", f"Not a host name: {', '.join(bad[:3])}")
    return clean


def env_out(e: TestEnvironment) -> dict[str, Any]:
    return {
        "id": e.id,
        "project_id": e.project_id,
        "name": e.name,
        "base_url": e.base_url,
        "allowed_hosts": e.allowed_hosts,
        "secret_names": e.secret_names,
        "capture": CAPTURE_DEFAULTS | e.capture,
        "authorized": e.authorized_at is not None,
        "authorized_at": e.authorized_at,
        "version": e.version,
        "created_at": e.created_at,
        "updated_at": e.updated_at,
    }


def list_envs(db: Session, project_id: uuid.UUID) -> list[TestEnvironment]:
    return list(
        db.execute(
            select(TestEnvironment)
            .where(TestEnvironment.project_id == project_id, TestEnvironment.deleted_at.is_(None))
            .order_by(TestEnvironment.name)
        ).scalars()
    )


def get_env(db: Session, project_id: uuid.UUID, env_id: uuid.UUID) -> TestEnvironment:
    e = db.get(TestEnvironment, env_id)
    if e is None or e.project_id != project_id or e.deleted_at is not None:
        raise not_found("Environment")
    return e


def _apply_secrets(e: TestEnvironment, secrets: dict[str, str | None]) -> None:
    """Set or (with None) remove secrets; values stay encrypted and are never returned."""
    for name in secrets:
        if not SECRET_NAME.match(name) or name in RESERVED:
            raise AppError(422, "invalid_secret_name", f"{name}: secret names look like E2E_USERNAME")
    current: dict[str, str] = json.loads(crypto.decrypt(e.secrets_encrypted)) if e.secrets_encrypted else {}
    for name, value in secrets.items():
        if value is None:
            current.pop(name, None)
        else:
            current[name] = value
    e.secrets_encrypted = crypto.encrypt(json.dumps(current)) if current else None
    e.secret_names = sorted(current)


def create(db: Session, access: ProjectAccess, user: User, data: dict[str, Any]) -> TestEnvironment:
    ensure_active(access)
    e = TestEnvironment(
        project_id=access.project_id,
        name=data["name"].strip(),
        base_url=_validate_url(data["base_url"]),
        allowed_hosts=_validate_hosts(data.get("allowed_hosts") or []),
        capture=CAPTURE_DEFAULTS | (data.get("capture") or {}),
        created_by=user.id,
    )
    if data.get("secrets"):
        _apply_secrets(e, data["secrets"])
    db.add(e)
    db.flush()
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="environment.created",
        entity_type="test_environment",
        entity_id=e.id,
        summary=f"Added environment {e.name}",
    )
    return e


def update(
    db: Session, access: ProjectAccess, user: User, env_id: uuid.UUID, data: dict[str, Any], if_match: str | None
) -> TestEnvironment:
    ensure_active(access)
    e = get_env(db, access.project_id, env_id)
    require_version(e.version, if_match)
    target_changed = False
    if data.get("name"):
        e.name = data["name"].strip()
    if data.get("base_url") and _validate_url(data["base_url"]) != e.base_url:
        e.base_url, target_changed = _validate_url(data["base_url"]), True
    if data.get("allowed_hosts") is not None:
        hosts = _validate_hosts(data["allowed_hosts"])
        target_changed = target_changed or hosts != e.allowed_hosts
        e.allowed_hosts = hosts
    if data.get("capture"):
        e.capture = CAPTURE_DEFAULTS | e.capture | data["capture"]
    if data.get("secrets"):
        _apply_secrets(e, data["secrets"])
    if target_changed and e.authorized_at is not None:
        e.authorized_at, e.authorized_by = None, None  # a new target needs a new decision
    e.version += 1
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="environment.updated",
        entity_type="test_environment",
        entity_id=e.id,
        summary=f"Updated environment {e.name}" + (" (authorization revoked)" if target_changed else ""),
    )
    return e


def authorize(
    db: Session, access: ProjectAccess, user: User, env_id: uuid.UUID, authorized: bool, if_match: str | None
) -> TestEnvironment:
    ensure_active(access)
    e = get_env(db, access.project_id, env_id)
    require_version(e.version, if_match)
    e.authorized_at, e.authorized_by = (datetime.now(UTC), user.id) if authorized else (None, None)
    e.version += 1
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="environment.authorized" if authorized else "environment.unauthorized",
        entity_type="test_environment",
        entity_id=e.id,
        summary=f"{'Authorized' if authorized else 'Revoked'} automation on {e.name} ({e.base_url})",
    )
    return e


def delete(db: Session, access: ProjectAccess, user: User, env_id: uuid.UUID) -> None:
    ensure_active(access)
    e = get_env(db, access.project_id, env_id)
    e.deleted_at, e.secrets_encrypted, e.authorized_at = datetime.now(UTC), None, None
    activity.record(
        db,
        project_id=access.project_id,
        actor_id=user.id,
        action="environment.deleted",
        entity_type="test_environment",
        entity_id=e.id,
        summary=f"Deleted environment {e.name}",
    )


def require_authorized(e: TestEnvironment) -> None:
    if e.authorized_at is None:
        raise AppError(
            409,
            "environment_not_authorized",
            "A project admin must authorize this environment before automation can run on it",
        )


def runtime(e: TestEnvironment) -> tuple[str, list[str], dict[str, str]]:
    """Base URL and allowed hosts as the container sees them, plus decrypted secrets (worker only)."""
    base = container_url(e.base_url)
    hosts = {
        urlsplit(base).hostname or "",
        *(urlsplit(container_url(f"http://{h}")).hostname or h for h in e.allowed_hosts),
    }
    secrets: dict[str, str] = json.loads(crypto.decrypt(e.secrets_encrypted)) if e.secrets_encrypted else {}
    return base, sorted(h for h in hosts if h), secrets
