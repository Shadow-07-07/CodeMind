from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.config import Settings, get_settings
from app.main import app
from app.services import accounts, retriever
from app.utils.errors import ServiceError

client = TestClient(app)
OWNER = {"Authorization": "Bearer " + "x" * 40}
PASSWORD = "my test passphrase 123"


@pytest.fixture(autouse=True)
def invites(monkeypatch):
    monkeypatch.setattr(get_settings(), "workspace_token", SecretStr("x" * 40))
    monkeypatch.setattr(get_settings(), "access_mode", "invites")
    # Keep independent tests from sharing the per-process admission window.
    from app.middleware import WorkspaceGuard

    monkeypatch.setattr(WorkspaceGuard, "admit", lambda self: True)


def invitation(username):
    response = client.post("/auth/invite", headers=OWNER, json={"username": username})
    assert response.status_code == 200, response.text
    item = response.json()
    return {"username": item["username"], "code": item["code"], "password": PASSWORD}


def bearer(result):
    assert result.status_code == 200, result.text
    return {"Authorization": "Bearer " + result.json()["token"]}


def member(name):
    return bearer(client.post("/auth/accept", json=invitation(name)))


def test_mode(monkeypatch):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, workspace_token="", access_mode="invites")
    with pytest.raises(ServiceError):
        retriever.workspace_summary()
    assert client.get("/ready").status_code == 200
    assert client.get("/workspace").headers["x-access-mode"] == "invites"
    assert client.get("/auth/members").status_code == 401
    assert client.post("/auth/invite", json={"username": "alice"}).status_code == 401
    monkeypatch.setattr(get_settings(), "access_mode", "shared")
    assert client.get("/auth/members", headers=OWNER).status_code == 404
    assert (
        client.post(
            "/auth/login", json={"username": "alice", "password": "x"}
        ).status_code
        == 404
    )


def test_one_time_invitation_and_revoke():
    data = invitation("Alice")
    assert data["username"] == "alice"
    assert (
        client.post("/auth/accept", json={**data, "password": "short"}).status_code
        == 422
    )
    assert (
        client.post("/auth/accept", json={**data, "username": "bob"}).status_code == 400
    )
    with ThreadPoolExecutor(2) as pool:
        results = list(
            pool.map(lambda _: client.post("/auth/accept", json=data), range(2))
        )
    assert sorted(r.status_code for r in results) == [200, 400]
    headers = bearer(next(r for r in results if r.status_code == 200))
    assert client.get("/auth/members", headers=headers).status_code == 403
    assert (
        client.post(
            "/auth/invite", headers=headers, json={"username": "eve"}
        ).status_code
        == 403
    )
    members = client.get("/auth/members", headers=OWNER).json()
    assert set(members[0]) == {"id", "username", "expires"}
    payload = {"id": members[0]["id"]}
    assert client.post("/auth/revoke", headers=headers, json=payload).status_code == 403
    assert client.post("/auth/revoke", headers=OWNER, json=payload).status_code == 200
    assert client.get("/workspace", headers=headers).status_code == 401
    assert (
        client.post(
            "/auth/login", json={"username": "alice", "password": PASSWORD}
        ).status_code
        == 401
    )
    assert client.post("/auth/accept", json=data).status_code == 400


def test_expiry_and_logout(monkeypatch):
    now = int(accounts.time())
    data = invitation("unused")
    headers = member("alice")
    login = {"username": "ALICE", "password": PASSWORD}
    assert (
        client.post("/auth/login", json={**login, "password": "incorrect"}).status_code
        == 401
    )
    second = bearer(client.post("/auth/login", json=login))
    assert client.post("/auth/logout", headers=headers).status_code == 200
    assert client.get("/workspace", headers=headers).status_code == 401
    assert client.get("/workspace", headers=second).json()["username"] == "alice"
    monkeypatch.setattr(accounts, "time", lambda: now + accounts.INVITE_TTL + 20)
    assert client.get("/workspace", headers=second).status_code == 401
    assert client.post("/auth/accept", json=data).status_code == 400


def test_separate_workspaces(monkeypatch):
    class Embeddings:
        def embed_documents(self, texts):
            return [[0, 1] for _ in texts]

        def embed_query(self, text):
            return [0, 1]

    monkeypatch.setattr(retriever, "get_embeddings", Embeddings)
    monkeypatch.setattr(
        "app.services.rag_pipeline.generate",
        lambda *a: {"candidates": [{"content": {"parts": [{"text": "answer"}]}}]},
    )
    users = [OWNER, member("alice"), member("bob")]

    def upload(i):
        result = client.post(
            "/upload", headers=users[i], files={"file": ("same.py", f"private = {i}")}
        )
        assert result.json()["workspace"]["documents"] == 1
        assert result.json()["workspace"]["owner"] == (i == 0)

    def query(i):
        resp = client.post(
            "/query", headers=users[i], json={"question": "what is private?"}
        )
        assert [s["content"] for s in resp.json()["sources"]] == [f"private = {i}"]

    with ThreadPoolExecutor(3) as pool:
        list(pool.map(upload, range(3)))
        list(pool.map(query, [0, 1, 2, 0, 2, 1]))
    assert client.post("/upload/reset", headers=users[1]).json()["cleared"]
    assert client.get("/workspace", headers=users[1]).json()["chunks"] == 0
    query(0)
    query(2)
    bob = next(x for x in accounts.members() if x["username"] == "bob")
    accounts.revoke(bob["id"])
    assert client.get("/workspace", headers=member("bob")).json()["chunks"] == 0
