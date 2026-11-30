"""The installation-wide language model, chosen by a super admin in the UI. Keys are stored encrypted and never
returned; only the last four characters are kept as a hint."""

import time
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ai_engine.llm.base import LLMError, LLMRequest
from ai_engine.llm.registry import build_provider
from app.core import crypto
from app.core.config import get_settings
from app.core.errors import AppError
from app.models import LLMSetting, User, UserAIKey
from app.schemas.admin import LLMSettingsIn
from app.services import activity, ai_runtime

TEST_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


def _row(db: Session) -> LLMSetting | None:
    return db.execute(select(LLMSetting)).scalar_one_or_none()


def out(db: Session) -> dict[str, Any]:
    row = _row(db)
    if row is None:
        s = get_settings()
        env_key = {"anthropic": s.anthropic_api_key, "openai": s.openai_api_key}.get(s.llm_provider)
        model = {"anthropic": s.anthropic_model, "openai": s.openai_model, "ollama": s.ollama_model}
        return {"source": "environment", "provider": s.llm_provider, "model": model.get(s.llm_provider, ""),
                "auth_mode": "api_key", "key_set": env_key is not None, "key_hint": "",
                "base_url": s.ollama_base_url if s.llm_provider == "ollama" else None,
                "effort": s.anthropic_effort, "updated_at": None, "updated_by": None}  # fmt: skip
    editor = db.get(User, row.updated_by) if row.updated_by else None
    return {"source": "settings", "provider": row.provider, "model": row.model, "auth_mode": row.auth_mode,
            "key_set": row.api_key_encrypted is not None, "key_hint": row.key_hint, "base_url": row.base_url,
            "effort": row.effort, "updated_at": row.updated_at,
            "updated_by": editor.name if editor else None}  # fmt: skip


def save(db: Session, user: User, body: LLMSettingsIn) -> dict[str, Any]:
    row = _row(db)
    new_key = (body.api_key or "").strip() or None
    # A stored key belongs to its provider; switching provider never reuses it.
    keep_key = row is not None and row.provider == body.provider and new_key is None
    uses_key = body.provider == "openai" or (body.provider == "anthropic" and body.auth_mode == "api_key")
    if body.provider in ("openai", "ollama") and not body.model.strip():
        raise AppError(422, "model_required", "Enter the model name for this provider.")
    if body.provider == "openai" and new_key is None and not keep_key and body.base_url is None:
        raise AppError(422, "api_key_required", "Enter the OpenAI API key.")
    if body.provider == "anthropic" and body.auth_mode == "api_key" and new_key is None and not keep_key:
        raise AppError(422, "api_key_required", "Enter the Anthropic API key, or use the signed-in account.")

    if row is None:
        row = LLMSetting(provider=body.provider)
        db.add(row)
    if uses_key and new_key is not None:
        row.api_key_encrypted, row.key_hint = crypto.encrypt(new_key), new_key[-4:]
    elif not (uses_key and keep_key):
        row.api_key_encrypted, row.key_hint = None, ""
    row.provider = body.provider
    row.model = body.model.strip()
    row.auth_mode = body.auth_mode if body.provider == "anthropic" else "api_key"
    row.base_url = str(body.base_url).rstrip("/") if body.base_url and body.provider in ("openai", "ollama") else None
    row.effort = body.effort
    row.updated_by = user.id
    db.flush()
    activity.record(db, actor_id=user.id, action="llm_settings.updated", entity_type="llm_settings", entity_id=row.id,
                    summary=f"AI model set to {row.provider}{f' · {row.model}' if row.model else ''}",
                    after={"provider": row.provider, "model": row.model, "auth_mode": row.auth_mode,
                           "key_changed": new_key is not None})  # fmt: skip
    db.commit()
    return out(db)


def reset(db: Session, user: User) -> dict[str, Any]:
    row = _row(db)
    if row is not None:
        db.delete(row)
        activity.record(db, actor_id=user.id, action="llm_settings.reset", entity_type="llm_settings",
                        entity_id=row.id, summary="AI model reset to the server environment")  # fmt: skip
        db.commit()
    return out(db)


def test(db: Session, user_id: uuid.UUID | None = None) -> dict[str, Any]:
    """One tiny structured call with the active settings (the user's own key when given). Costs a few tokens."""
    try:
        provider = build_provider(ai_runtime.llm_config(user_id))
    except ValueError as exc:  # e.g. no model name
        return {"ok": False, "provider": "", "model": "", "latency_ms": 0, "message": str(exc)}
    if provider is None:
        return {"ok": False, "provider": "none", "model": "", "latency_ms": 0, "message": "No AI model is set."}
    started = time.monotonic()
    request = LLMRequest(system="You check that an API connection works.", user='Reply with {"ok": true}.',
                         schema=TEST_SCHEMA, schema_name="connection_test", max_output_tokens=4000)  # fmt: skip
    try:
        result = provider.complete_json(request)
    except LLMError as exc:
        return {"ok": False, "provider": provider.name, "model": provider.model,
                "latency_ms": int((time.monotonic() - started) * 1000), "message": str(exc)}  # fmt: skip
    return {"ok": True, "provider": provider.name, "model": result.model,
            "latency_ms": int((time.monotonic() - started) * 1000), "message": "Connected."}  # fmt: skip


# ---- personal keys ------------------------------------------------------------------------------


def _personal(db: Session, user: User) -> UserAIKey | None:
    return db.execute(select(UserAIKey).where(UserAIKey.user_id == user.id)).scalar_one_or_none()


def personal_out(db: Session, user: User) -> dict[str, Any]:
    row = _personal(db, user)
    return {"key_set": row is not None, "key_hint": row.key_hint if row else "",
            "updated_at": row.updated_at if row else None}  # fmt: skip


def personal_save(db: Session, user: User, api_key: str) -> dict[str, Any]:
    key = api_key.strip()
    if not key.startswith("sk-ant-"):
        raise AppError(422, "invalid_key", "That does not look like an Anthropic API key (it starts with sk-ant-).")
    row = _personal(db, user)
    if row is None:
        row = UserAIKey(user_id=user.id, api_key_encrypted="", key_hint="")
        db.add(row)
    row.api_key_encrypted, row.key_hint = crypto.encrypt(key), key[-4:]
    db.flush()
    activity.record(db, actor_id=user.id, action="ai_key.saved", entity_type="user", entity_id=user.id,
                    summary="Saved a personal Claude key")  # fmt: skip
    db.commit()
    return personal_out(db, user)


def personal_delete(db: Session, user: User) -> dict[str, Any]:
    row = _personal(db, user)
    if row is not None:
        db.delete(row)
        activity.record(db, actor_id=user.id, action="ai_key.removed", entity_type="user", entity_id=user.id,
                        summary="Removed the personal Claude key")  # fmt: skip
        db.commit()
    return personal_out(db, user)


def personal_test(db: Session, user: User) -> dict[str, Any]:
    if _personal(db, user) is None:
        return {"ok": False, "provider": "", "model": "", "latency_ms": 0, "message": "Save your key first."}
    return test(db, user.id)
