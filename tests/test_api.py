import io

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "research" in body


def test_formats_listing():
    r = client.get("/api/formats")
    assert r.status_code == 200
    body = r.json()
    ids = {t["id"] for t in body["targets"]}
    assert {"markdown", "html", "text"}.issubset(ids)


def test_model_format_endpoint_fallback():
    # No API key in tests -> heuristic fallback, but endpoint must still work.
    r = client.get("/api/model-format", params={"model": "whatever-model"})
    assert r.status_code == 200
    body = r.json()
    assert body["best_format"] == "markdown"
    assert body["researched"] is False


def test_convert_endpoint_already_optimal():
    files = {"file": ("doc.md", b"# Title\n\nbody", "text/markdown")}
    # Heuristic best is markdown; a .md upload should need no conversion.
    r = client.post("/api/convert", data={"model": "any-model"}, files=files)
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "already_optimal"
    assert "download" not in body


def test_convert_endpoint_with_override_and_download():
    files = {"file": ("page.html", b"<h1>Hi</h1><p>x</p>", "text/html")}
    r = client.post(
        "/api/convert",
        data={"model": "any-model", "target": "markdown"},
        files=files,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == "converted_override"
    assert "download" in body
    # Follow the download link.
    dl = client.get(body["download"]["url"])
    assert dl.status_code == 200
    assert b"Hi" in dl.content
