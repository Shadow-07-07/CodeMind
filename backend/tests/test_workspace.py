from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.config import Settings, get_settings
from app.main import app
from app.services import retriever
from app.utils.errors import ServiceError

client = TestClient(app)


def upload(text=b"def add(): pass", reset=False):
    return client.post(
        "/upload", params={"reset": reset}, files={"file": ("code.py", text)}
    )


class Embeddings:
    def embed_documents(self, texts):
        return [[0, 1] if "add" in s else [1, 0] for s in texts]

    def embed_query(self, text):
        return [0, 2]


@pytest.fixture
def embeddings(monkeypatch):
    fake = Embeddings()
    monkeypatch.setattr(retriever, "get_embeddings", lambda: fake)
    return fake


def test_production_requires_token():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production", workspace_token="")
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            workspace_token="x" * 32,
            cors_origins="*",
        )


def test_authentication(monkeypatch):
    token = "x" * 32
    monkeypatch.setattr(get_settings(), "workspace_token", SecretStr(token))
    assert client.get("/health").json()["auth_required"]
    assert client.get("/workspace").status_code == 401
    for path in ("/upload", "/upload/reset", "/query"):
        response = client.post(path, content=b"not a valid body")
        assert response.status_code == 401
        assert response.headers["x-request-id"]
    response = client.get("/workspace", headers={"Authorization": "Bearer " + token})
    assert response.json()["chunks"] == 0


def test_readiness(monkeypatch):
    assert client.get("/ready").status_code == 200
    monkeypatch.setattr(get_settings(), "google_api_key", SecretStr(""))
    assert client.get("/health").json()["status"] == "degraded"
    assert client.get("/ready").status_code == 503


@pytest.mark.parametrize(
    "body",
    [
        {"question": "   "},
        {"question": "x" * 4001},
        {"question": "ok", "k": 0},
        {"question": "ok", "history": [{"role": "system", "content": "oops"}]},
        {"question": "ok", "history": [{"role": "user", "content": "why"}] * 7},
    ],
)
def test_invalid_queries(body):
    response = client.post("/query", json=body)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)


def test_body_limits(monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_size_mb", 1)
    assert upload(b"a" * (1024**2 + 1)).status_code == 413
    assert client.post("/query", content=b"x" * 300000).status_code == 413
    assert client.post("/query", content=iter([b"x" * 300000])).status_code == 413
    monkeypatch.setattr(get_settings(), "max_upload_chunks", 1)
    assert upload(b"x" * 2000).status_code == 413


@pytest.mark.parametrize("path", ["../secrets.py", r"..\a.py", "C:/temp/a.py", "/a.py"])
def test_unsafe_archive(path):
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr(path, "example")
    assert (
        client.post(
            "/upload", files={"file": ("test.zip", data.getvalue())}
        ).status_code
        == 400
    )


def test_invalid_archive():
    assert (
        client.post("/upload", files={"file": ("test.zip", b"bad")}).status_code == 400
    )


@pytest.mark.parametrize("native", [True, False])
def test_persistence_search_reset(embeddings, monkeypatch, native):
    if native:
        monkeypatch.setattr(retriever, "faiss", None)
    assert upload(b"def remove(): pass").status_code == 200
    assert upload().json()["workspace"]["documents"] == 2
    retriever._invalidate()
    assert "add" in retriever.get_relevant_documents("add", 1)[0].page_content
    assert upload(b"def other(): pass", reset=True).json()["workspace"]["chunks"] == 1
    assert "other" in retriever.get_relevant_documents("add", 1)[0].page_content
    assert client.post("/upload/reset").json()["cleared"]
    assert not client.post("/upload/reset").json()["cleared"]
    assert client.post("/query", json={"question": "explain"}).status_code == 400


def test_failed_writes_preserve_previous_index(embeddings, monkeypatch):
    revision = upload().json()["workspace"]["revision"]
    monkeypatch.setattr(embeddings, "embed_documents", lambda texts: [[0, 0]])
    assert upload(reset=True).status_code == 502
    assert upload().status_code == 502
    assert retriever.workspace_summary()["revision"] == revision
    monkeypatch.setattr(get_settings(), "gemini_embedding_model", "different")
    assert upload().status_code == 409
    assert client.get("/ready").status_code == 503


def test_concurrent_change_rejected(embeddings, monkeypatch):
    upload()

    def overlapping_upload(texts):
        retriever.clear_vector_store()
        return [[1, 0]]

    monkeypatch.setattr(embeddings, "embed_documents", overlapping_upload)
    assert upload().status_code == 409
    assert retriever.workspace_summary()["chunks"] == 0


def test_stale_browser_cannot_query_or_mutate_new_index(embeddings):
    revision = upload().json()["workspace"]["revision"]
    headers = {"X-Workspace-Revision": revision}
    assert upload(reset=True).status_code == 200
    assert client.post("/upload/reset", headers=headers).status_code == 409
    assert (
        client.post("/query", headers=headers, json={"question": "explain"}).status_code
        == 409
    )
    assert (
        client.post(
            "/upload", headers=headers, files={"file": ("new.py", b"test")}
        ).status_code
        == 409
    )
    assert retriever.workspace_summary()["chunks"] == 1


def test_storage_failure_rolls_back_replacement(embeddings, tmp_path):
    import sqlite3

    revision = upload().json()["workspace"]["revision"]
    db = sqlite3.connect(tmp_path / "workspace.sqlite3")
    try:
        db.execute("""CREATE TRIGGER reject_new_chunks BEFORE INSERT ON chunks
                     BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
    finally:
        db.close()
    assert upload(b"def another(): pass", reset=True).status_code == 503
    assert retriever.workspace_summary()["revision"] == revision
    assert "add" in retriever.get_relevant_documents("add", 1)[0].page_content


def test_request_capacity(monkeypatch):
    from app.middleware import WorkspaceGuard

    monkeypatch.setattr(WorkspaceGuard, "admit", lambda self: False)
    response = client.post("/upload/reset")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "15"
    assert client.get("/health").status_code == 200


def test_provider_contract(monkeypatch):
    calls = []

    def provider(url, headers, json, timeout):
        assert "offline-key" not in url
        assert headers["x-goog-api-key"] == "offline-key"
        calls.append(json)
        if url.endswith(":batchEmbedContents"):
            data = {"embeddings": [{"values": [1, 2]} for _ in json["requests"]]}
        else:
            data = {"candidates": [{"content": {"parts": [{"text": "Example [1]"}]}}]}
        return httpx.Response(200, json=data, request=httpx.Request("POST", url))

    monkeypatch.setattr("app.services.gemini.httpx.post", provider)
    assert upload().status_code == 200
    response = client.post("/query", json={"question": "what does add do?"})
    assert response.json()["answer"] == "Example [1]"
    assert response.json()["sources"][0]["source"] == "code.py"
    assert [c["requests"][0]["taskType"] for c in calls[:2]] == [
        "RETRIEVAL_DOCUMENT",
        "RETRIEVAL_QUERY",
    ]
    assert "code.py" in calls[2]["contents"][0]["parts"][0]["text"]


def test_sanitized_failure(monkeypatch, caplog):
    def fail(**kwargs):
        raise RuntimeError("private content offline-key")

    monkeypatch.setattr("app.routes.query.answer_question", fail)
    response = client.post("/query", json={"question": "secret question"})
    assert response.status_code == 500
    for value in ("offline-key", "private content", "secret question"):
        assert value not in response.text + caplog.text


def test_provider_rate_limit(monkeypatch):
    monkeypatch.setattr(
        "app.services.gemini.httpx.post", lambda *a, **kw: httpx.Response(429)
    )
    with pytest.raises(ServiceError) as error:
        retriever.get_embeddings().embed_query("example")
    assert error.value.status == 429


@pytest.mark.parametrize("last_status", [200, 503])
def test_gemini_temporary_unavailability(monkeypatch, last_status):
    from app.services.gemini import generate

    responses = iter([503, last_status])
    delays = []

    def provider(url, **kwargs):
        return httpx.Response(
            next(responses),
            headers={"Retry-After": "3"},
            json={"ok": True},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("app.services.gemini.httpx.post", provider)
    monkeypatch.setattr("app.services.gemini.sleep", delays.append)
    if last_status == 200:
        assert generate("model", "generateContent", {}) == {"ok": True}
    else:
        with pytest.raises(ServiceError) as error:
            generate("model", "generateContent", {})
        assert error.value.status == 503
    assert delays == [3]


def test_gemini_retry_respects_deadline(monkeypatch):
    from app.services.gemini import generate

    monkeypatch.setattr(
        "app.services.gemini.httpx.post",
        lambda *a, **kw: httpx.Response(503, headers={"Retry-After": "90"}),
    )
    monkeypatch.setattr(
        "app.services.gemini.sleep", lambda delay: pytest.fail("Should not wait")
    )
    with pytest.raises(ServiceError) as error:
        generate("model", "generateContent", {}, timeout=5)
    assert error.value.status == 503
