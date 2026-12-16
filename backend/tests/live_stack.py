"""Opt-in live Gemini test against a local, empty Compose workspace."""

import argparse
import re
import subprocess
import time
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
from dotenv import dotenv_values
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

ROOT = Path(__file__).resolve().parents[2]


def archive():
    data = BytesIO()
    with ZipFile(data, "w") as bundle:
        bundle.writestr(
            "demo/queue.py", "def queue_name():\n    return 'juniper-731'\n"
        )
        bundle.writestr(
            "demo/README.md", "The worker reads its name from queue_name()."
        )
        bundle.writestr("demo/node_modules/vendor.js", "ignored")
    return data.getvalue()


def pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=200)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 12 100 Td (Release color: teal) Tj ET")
    page.replace_contents(stream)
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def restart_backend(client):
    subprocess.run(
        ["docker", "compose", "restart", "backend"], cwd=ROOT, check=True, timeout=60
    )
    for _ in range(30):
        try:
            if client.get("/ready", timeout=3).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(1)
    raise RuntimeError("Backend did not become ready after restart.")


def exercise(client, restart):
    def check(method, path, status=200, **kwargs):
        response = client.request(method, path, **kwargs)
        if response.status_code != status:
            request_id = response.headers.get("x-request-id", "unknown")
            raise RuntimeError(
                f"{path} expected {status}, got {response.status_code}, request {request_id}"
            )
        return response

    html = check("GET", "/")
    assert "CodeMind" in html.text and "content-security-policy" in html.headers
    assets = re.findall(r'"/assets/([^"]+)"', html.text)
    assert len(assets) >= 2
    for asset in assets:
        assert check("GET", "/assets/" + asset).content
    assert check("GET", "/health").json()["auth_required"]
    assert check("GET", "/ready").json()["ready"]
    check("GET", "/workspace", 401)
    for path in ("/upload", "/query", "/upload/reset"):
        check("POST", path, 401)
    print("PASS frontend assets, security headers, health and unauthorized requests")

    token = dotenv_values(ROOT / "backend" / ".env").get("WORKSPACE_TOKEN")
    if not token:
        raise RuntimeError("Set WORKSPACE_TOKEN in backend/.env before testing.")
    client.headers["Authorization"] = f"Bearer {token}"
    before = check("GET", "/workspace").json()
    if before["revision"] is not None or before["chunks"] or before["documents"]:
        raise RuntimeError("Refusing to test against a nonempty workspace.")
    print("Using", before["chat_model"], "and", before["engine"])
    client.headers["X-Workspace-Revision"] = "empty"
    check("POST", "/query", 400, json={"question": "Is anything indexed?"})
    check("POST", "/query", 422, json={"question": "   "})
    check("POST", "/upload", 400, files={"file": ("bad.zip", b"invalid")})
    check("POST", "/upload", 400, files={"file": ("bad.exe", b"invalid")})
    print("PASS empty index, validation, unsupported file and malformed archive")
    revision = None

    def upload(name, data, reset=False):
        nonlocal revision
        result = check(
            "POST", "/upload", params={"reset": reset}, files={"file": (name, data)}
        ).json()
        revision = result["workspace"]["revision"]
        if not revision:
            raise RuntimeError("Upload returned no revision.")
        client.headers["X-Workspace-Revision"] = revision
        return result

    try:
        result = upload("project.zip", archive())
        assert result["documents"] == 2 and result["chunks"] == 2
        assert result["workspace"]["documents"] == 2
        print("PASS ZIP ingestion, ignored directories and live embeddings")
        previous = revision
        assert (
            upload("notes.txt", b"Worker registration is local.")["workspace"][
                "documents"
            ]
            == 3
        )
        check("POST", "/upload/reset", 409, headers={"X-Workspace-Revision": previous})
        check("POST", "/upload?reset=true", 400, files={"file": ("empty.md", b" ")})
        if restart:
            restart_backend(client)
        current = check("GET", "/workspace").json()
        assert current["revision"] == revision and current["chunks"] == 3
        print(
            "PASS append, rejected replacement and revision conflicts",
            "after restart" if restart else "",
        )

        question = "What exact string does queue_name return? Cite the source number."
        answer = check("POST", "/query", json={"question": question, "k": 3}).json()
        assert "juniper-731" in answer["answer"].lower(), (
            "Answer omitted the queue name"
        )
        assert any(
            s["source"] == "demo/queue.py" and "juniper-731" in s["content"]
            for s in answer["sources"]
        )
        print("PASS live question, expected answer and file citation")
        follow_up = check(
            "POST",
            "/query",
            json={
                "question": "What are the three digits at the end of that string?",
                "history": [
                    {"role": "user", "content": question},
                    {"role": "assistant", "content": answer["answer"]},
                ],
            },
        ).json()
        assert "731" in follow_up["answer"], "Unexpected follow-up answer"
        print("PASS conversational follow-up")

        result = upload("release.pdf", pdf(), reset=True)
        assert result["workspace"]["chunks"] == 1
        answer = check(
            "POST", "/query", json={"question": "What is the release color?"}
        ).json()
        assert "teal" in answer["answer"].lower()
        assert [s["source"] for s in answer["sources"]] == ["release.pdf"]
        print("PASS PDF extraction, replacement, retrieval isolation and answer")
    finally:
        if revision:
            # The revision header prevents removal of a competing user's changes.
            check("POST", "/upload/reset")
            assert check("GET", "/workspace").json()["chunks"] == 0
            print("PASS cleanup of synthetic documents")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--restart",
        action="store_true",
        help="Restart the local Compose backend to verify persistence",
    )
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Run tests without Python optimization flags.")
    with httpx.Client(
        base_url="http://127.0.0.1:5173", timeout=125, trust_env=False
    ) as client:
        exercise(client, args.restart)
