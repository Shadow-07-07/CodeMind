import pytest
from pydantic import SecretStr

from app.config import get_settings


@pytest.fixture(autouse=True)
def isolated_workspace(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "vector_store_path", tmp_path)
    monkeypatch.setattr(settings, "workspace_token", SecretStr(""))
    monkeypatch.setattr(settings, "access_mode", "shared")
    monkeypatch.setattr(settings, "google_api_key", SecretStr("offline-key"))
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr(""))

    def offline(*args, **kwargs):
        pytest.fail("Unmocked Gemini request")

    monkeypatch.setattr("app.services.gemini.httpx.post", offline)
