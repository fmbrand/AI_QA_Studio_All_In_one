"""Installation settings that only super admins can change."""

from fastapi import APIRouter

from app.api.deps import DB, SuperAdmin
from app.schemas import admin as s
from app.schemas.common import Envelope, ok
from app.services import llm_settings

router = APIRouter(tags=["admin"])


@router.get("/admin/llm", response_model=Envelope[s.LLMSettingsOut])
def get_llm(_: SuperAdmin, db: DB) -> dict:
    """The active language model settings. The key itself is never returned."""
    return ok(llm_settings.out(db))


@router.put("/admin/llm", response_model=Envelope[s.LLMSettingsOut])
def put_llm(body: s.LLMSettingsIn, user: SuperAdmin, db: DB) -> dict:
    """Takes effect immediately for the API and the worker. Leave `api_key` empty to keep the stored key."""
    return ok(llm_settings.save(db, user, body))


@router.delete("/admin/llm", response_model=Envelope[s.LLMSettingsOut])
def delete_llm(user: SuperAdmin, db: DB) -> dict:
    """Forget the UI settings and fall back to the backend environment."""
    return ok(llm_settings.reset(db, user))


@router.post("/admin/llm/test", response_model=Envelope[s.LLMTestOut])
def test_llm(_: SuperAdmin, db: DB) -> dict:
    """One tiny call with the active settings (costs a few tokens)."""
    return ok(llm_settings.test(db))
