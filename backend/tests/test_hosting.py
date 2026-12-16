from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from pydantic import SecretStr
import pytest

from app.config import RENDER_HOST, VERCEL_ORIGIN, Settings, get_settings
from app.main import app


def test_render_defaults_and_storage(tmp_path):
    def load():
        return Settings(
            _env_file=None,
            render_external_hostname=RENDER_HOST,
            vector_store_path=tmp_path,
        )

    settings = load()
    assert settings.app_env == "production"
    assert settings.access_mode == "self_service"
    assert not settings.workspace_token
    assert settings.parsed_cors_origins == [VERCEL_ORIGIN]
    assert settings.key_encryption_secret == load().key_encryption_secret
    assert len(settings.key_encryption_secret.get_secret_value()) == 64
    local = Settings(_env_file=None, render_external_hostname="other.onrender.com")
    assert VERCEL_ORIGIN not in local.parsed_cors_origins


def test_render_overrides(tmp_path):
    settings = Settings(
        _env_file=None,
        render_external_hostname=RENDER_HOST,
        vector_store_path=tmp_path,
        cors_origins="https://example.org",
        workspace_token="x" * 40,
        key_encryption_secret="b" * 64,
    )
    assert settings.parsed_cors_origins == ["https://example.org"]
    assert settings.key_encryption_secret == SecretStr("b" * 64)
    assert not (tmp_path / ".personal-key").exists()


@pytest.fixture
def deployed(tmp_path, monkeypatch):
    cfg = Settings(
        _env_file=None, render_external_hostname=RENDER_HOST, vector_store_path=tmp_path
    )
    for field in (
        "app_env",
        "access_mode",
        "key_encryption_secret",
        "cors_origins",
        "workspace_token",
    ):
        monkeypatch.setattr(get_settings(), field, getattr(cfg, field))
    # Rebuild the real CORS middleware with the deployment origins.
    middleware = next(m for m in app.user_middleware if m.cls is CORSMiddleware)
    monkeypatch.setitem(middleware.kwargs, "allow_origins", cfg.parsed_cors_origins)
    monkeypatch.setattr(app, "middleware_stack", None)
    return TestClient(app, headers={"Origin": VERCEL_ORIGIN})


def test_browser_can_authenticate_but_never_get_anonymous_owner_access(deployed):
    headers = {
        "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "authorization",
    }
    assert deployed.options("/workspace", headers=headers).status_code == 200
    assert (
        deployed.options(
            "/workspace", headers={**headers, "Origin": "https://unrelated.vercel.app"}
        ).status_code
        == 400
    )
    assert deployed.get("/health").json()["auth_required"]
    r = deployed.get("/workspace")
    assert r.status_code == 401
    assert r.headers["access-control-allow-origin"] == VERCEL_ORIGIN
    assert "X-Access-Mode" in r.headers["access-control-expose-headers"]
    assert r.headers["x-access-mode"] == "self_service"
    assert deployed.post("/query", json={"question": "test"}).status_code == 401
    assert deployed.post("/upload/reset").status_code == 401
    assert deployed.get("/auth/members").status_code == 401
    result = deployed.post(
        "/auth/register",
        json={
            "username": "tester",
            "password": "example password only",
            "workspace_name": "Demo",
        },
    )
    assert result.status_code == 200
    auth_header = {"Authorization": "Bearer " + result.json()["token"]}
    summary = deployed.get("/workspace", headers=auth_header).json()
    assert summary["personal"] and not summary["owner"] and not summary["configured"]
    assert deployed.post("/upload", headers=auth_header).status_code == 403
