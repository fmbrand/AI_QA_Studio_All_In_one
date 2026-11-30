"""Super-admin AI model settings: only super admins, keys encrypted and never returned, DB overrides env."""

from fastapi.testclient import TestClient
from sqlalchemy import select, update

from ai_engine.llm.base import LLMError
from ai_engine.llm.fake import ScriptedProvider
from app.models import LLMSetting, User
from app.services import ai_runtime, llm_settings
from tests.conftest import register

KEY = "sk-ant-test-secret-9876"


def test_llm_settings_lifecycle(client: TestClient, session_factory, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    admin = register(client, "root@example.com")
    member = register(client, "member@example.com")
    with session_factory() as db:
        db.execute(update(User).where(User.email == "root@example.com").values(is_superadmin=True))
        db.commit()

    for method in ("get", "put", "delete"):
        kw = {"json": {"provider": "none"}} if method == "put" else {}
        res = getattr(member, method)("/api/v1/admin/llm", **kw)
        assert res.status_code == 403, res.text
    assert member.post("/api/v1/admin/llm/test").status_code == 403

    assert admin.get("/api/v1/admin/llm").json()["data"]["source"] == "environment"
    assert not ai_runtime.llm_configured()

    # Anthropic with an API key needs the key; it is stored encrypted and only a hint comes back.
    res = admin.put("/api/v1/admin/llm", json={"provider": "anthropic", "auth_mode": "api_key"})
    assert res.status_code == 422 and res.json()["code"] == "api_key_required"
    res = admin.put("/api/v1/admin/llm", json={"provider": "anthropic", "api_key": KEY, "effort": "medium"})
    assert res.status_code == 200, res.text
    assert KEY not in res.text
    data = res.json()["data"]
    assert data["source"] == "settings" and data["key_set"] and data["key_hint"] == "9876"
    assert data["model"] == "" and data["updated_by"] == "Test User"
    with session_factory() as db:
        row = db.execute(select(LLMSetting)).scalar_one()
        assert row.api_key_encrypted and KEY not in row.api_key_encrypted
    cfg = ai_runtime.llm_config()
    assert (cfg.provider, cfg.anthropic_api_key, cfg.anthropic_effort) == ("anthropic", KEY, "medium")
    assert cfg.anthropic_model == "claude-opus-5-5"  # default when no model is given
    status = admin.get("/api/v1/ai/status").json()["data"]["llm"]
    assert status == {"configured": True, "provider": "anthropic", "model": "claude-opus-5-5", "source": "settings"}

    # Saving again without a key keeps it; the signed-in account mode drops it.
    admin.put("/api/v1/admin/llm", json={"provider": "anthropic", "model": "claude-sonnet-5-5"})
    assert ai_runtime.llm_config().anthropic_api_key == KEY
    data = admin.put("/api/v1/admin/llm", json={"provider": "anthropic", "auth_mode": "account"}).json()["data"]
    assert data["auth_mode"] == "account" and not data["key_set"]
    assert ai_runtime.llm_config().anthropic_api_key is None  # the SDK uses the server's `ant auth login` profile

    # Other providers: Ollama needs a model; an OpenAI-compatible server with its own URL needs no key.
    res = admin.put("/api/v1/admin/llm", json={"provider": "ollama"})
    assert res.json()["code"] == "model_required"
    admin.put("/api/v1/admin/llm", json={"provider": "ollama", "model": "qwen2.5:7b"})
    assert ai_runtime.llm_config().ollama_base_url == "http://localhost:11434/v1"
    res = admin.put("/api/v1/admin/llm", json={"provider": "openai", "model": "gpt-x"})
    assert res.json()["code"] == "api_key_required"
    local = {"provider": "openai", "model": "local-model", "base_url": "http://localhost:1234/v1/"}
    res = admin.put("/api/v1/admin/llm", json=local)
    assert res.status_code == 200, res.text
    cfg = ai_runtime.llm_config()
    assert (cfg.openai_base_url, cfg.openai_model) == ("http://localhost:1234/v1", "local-model")

    # Test connection uses the active settings and reports provider errors as a message.
    monkeypatch.setattr(llm_settings, "build_provider", lambda _cfg: ScriptedProvider([{"ok": True}]))
    data = admin.post("/api/v1/admin/llm/test").json()["data"]
    assert data["ok"] and data["model"] == "scripted-test-model"
    monkeypatch.setattr(llm_settings, "build_provider",
                        lambda _cfg: ScriptedProvider([LLMError("bad key", retryable=False)]))  # fmt: skip
    data = admin.post("/api/v1/admin/llm/test").json()["data"]
    assert not data["ok"] and data["message"] == "bad key"

    # Reset falls back to the environment (LLM_PROVIDER=none in tests).
    data = admin.delete("/api/v1/admin/llm").json()["data"]
    assert data["source"] == "environment" and not ai_runtime.llm_configured()
