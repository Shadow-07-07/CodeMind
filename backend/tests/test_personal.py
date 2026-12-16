import json
import time
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from google.auth import jwt
from google.auth.crypt import RSASigner
from pydantic import SecretStr, ValidationError

from app.config import get_settings, Settings
from app.main import app
from app.services.accounts import accounts
from app.middleware import WorkspaceGuard

client = TestClient(app)
login = {"username": "public-user", "password": "an example test password"}
data = {**login, "workspace_name": "Test lab"}
key = "private-test-key-0123456789"


@pytest.fixture(autouse=True)
def enable(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "access_mode", "self_service")
    monkeypatch.setattr(settings, "workspace_token", SecretStr("z" * 40))
    monkeypatch.setattr(settings, "key_encryption_secret", SecretStr("ac" * 32))
    monkeypatch.setattr(settings, "google_client_id", "app.apps.googleusercontent.com")
    monkeypatch.setattr(WorkspaceGuard, "admit", lambda self: True)
    return settings


def bearer(token):
    return {"Authorization": "Bearer " + token}


def signup():
    response = client.post("/auth/register", json=data)
    assert response.status_code == 200, response.text
    info = response.json()
    return bearer(info["token"]), bearer(info["workspace_token"])


def test_registration_and_token_lifecycle():
    session, token = signup()
    assert client.post("/auth/register", json=data).status_code == 409
    assert (
        client.post("/auth/register", json={**data, "username": "OWNER"}).status_code
        == 409
    )
    assert (
        client.post(
            "/auth/register", json={**data, "username": "abc", "personal": False}
        ).status_code
        == 422
    )
    assert client.get("/workspace", headers=token).json()["can_manage"] is False
    assert client.post("/auth/personal/token", headers=token).status_code == 403
    assert (
        client.post("/auth/personal/key", headers=token, json={"key": key}).status_code
        == 403
    )
    assert client.get("/auth/members", headers=session).status_code == 403
    client.post(
        "/auth/personal/name", headers=session, json={"workspace_name": "Second"}
    )
    new = bearer(
        client.post("/auth/personal/token", headers=session).json()["workspace_token"]
    )
    assert client.get("/workspace", headers=token).status_code == 401
    assert client.get("/workspace", headers=new).json()["workspace_name"] == "Second"
    assert client.post("/auth/logout", headers=session).status_code == 200
    assert client.get("/workspace", headers=session).status_code == 401
    result = client.post("/auth/login", json=login).json()
    assert "workspace_token" not in result
    assert client.get("/workspace", headers=bearer(result["token"])).json()[
        "can_manage"
    ]


def test_personal_provider_isolation(monkeypatch, enable):
    calls = []

    def provider(url, headers, json, timeout):
        calls.append(headers["x-goog-api-key"])
        result = (
            {"embeddings": [{"values": [1, 2]}]}
            if "batchEmbedContents" in url
            else {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}
        )
        return httpx.Response(200, json=result, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.gemini.httpx.post", provider)
    session, token = signup()
    other = bearer(
        client.post("/auth/register", json={**data, "username": "second"}).json()[
            "token"
        ]
    )
    for h, value in ((session, key), (other, key + "2")):
        assert not client.get("/workspace", headers=h).json()["configured"]
        assert (
            client.post(
                "/upload", headers=h, files={"file": ("test.py", b"hello")}
            ).status_code
            == 403
        )
        assert client.post(
            "/auth/personal/key", headers=h, json={"key": value}
        ).json() == {"configured": True}
        assert value not in client.get("/workspace", headers=h).text
        assert (
            client.post(
                "/upload", headers=h, files={"file": ("test.py", b"hello")}
            ).status_code
            == 200
        )
    assert (
        client.post("/query", headers=token, json={"question": "what?"}).status_code
        == 200
    )
    assert calls == [key, key + "2", key, key]
    with accounts() as db:
        blob, token_hash = db.execute(
            "SELECT key_blob,token_hash FROM personal JOIN members ON account=id WHERE username=?",
            (login["username"],),
        ).fetchone()
        assert (
            key.encode() not in blob
            and token_hash != token["Authorization"][7:].encode()
        )
        db.execute("UPDATE personal SET key_blob=?", (blob,))
    assert (
        client.post("/query", headers=other, json={"question": "what?"}).status_code
        == 503
    )
    assert (
        client.post(
            "/auth/personal/key", headers=session, json={"key": None}
        ).status_code
        == 200
    )
    assert (
        client.post("/query", headers=token, json={"question": "what?"}).status_code
        == 403
    )
    assert len(calls) == 4
    enable.access_mode = "invites"
    assert client.get("/workspace", headers=token).status_code == 401
    assert client.post("/auth/login", json=login).status_code == 401
    assert client.post("/auth/register", json=data).status_code == 404


def test_google_verified_sign_in(enable, monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    signer = RSASigner(private, key_id="test")
    public = private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    response = SimpleNamespace(
        status=200, data=json.dumps({"test": public.decode()}).encode()
    )
    monkeypatch.setattr(
        "app.services.personal.Request", lambda: lambda *a, **kw: response
    )

    def google(nonce, **override):
        now = int(time.time())
        claims = {
            "aud": enable.google_client_id,
            "iss": "https://accounts.google.com",
            "sub": "123",
            "iat": now,
            "exp": now + 600,
            "nonce": nonce,
            **override,
        }
        credential = jwt.encode(signer, claims).decode()
        return client.post(
            "/auth/google", json={"credential": credential, "nonce": nonce}
        )

    first = google("a" * 32)
    assert first.status_code == 200, first.text
    assert first.json()["workspace_token"]
    assert google("a" * 32).status_code == 401
    assert google("b" * 32, aud="other").status_code == 401
    assert google("c" * 32, iss="other").status_code == 401
    again = google("d" * 32).json()
    assert "workspace_token" not in again

    def workspace(result):
        return client.get("/workspace", headers=bearer(result["token"])).json()

    assert workspace(again) == workspace(first.json())
    assert not workspace(again)["configured"]


def test_self_service_config(enable):
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            workspace_token="x" * 32,
            access_mode="self_service",
            key_encryption_secret="",
        )
    enable.google_api_key = SecretStr("")
    assert client.get("/ready").status_code == 200
    enable.max_personal_accounts = 1
    signup()
    assert (
        client.post("/auth/register", json={**data, "username": "other"}).status_code
        == 409
    )
